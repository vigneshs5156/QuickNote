"""Keeps each store's data apart.

Every table that belongs to a store mixes in StoreScoped. Once a request knows its store (security.current_user
calls use_store), two session hooks do the rest:

  - every SELECT, UPDATE and DELETE gets `store_id = <that store>` added for each store-owned table in it,
    including joins, subqueries, Session.get() and relationship loads;
  - every new row is stamped with the store, and a row of another store can't be saved.

A query on a store-owned table with no store set raises MissingStore instead of reading every shop's data.
Code that really must cross stores (sign-in, start-up) wraps itself in `with all_stores(db):`.
"""

from contextlib import contextmanager

from sqlalchemy import ForeignKey, event
from sqlalchemy.orm import Mapped, Session, declared_attr, mapped_column, with_loader_criteria

_STORE = "store_id"
_ALL = "all_stores"


class MissingStore(RuntimeError):
    """A store-owned table was used before the request's store was known."""


class StoreScoped:
    """Mixin for tables whose rows belong to one store."""

    @declared_attr
    def store_id(cls) -> Mapped[int]:
        return mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), index=True)


def use_store(db: Session, store_id: int) -> None:
    db.info[_STORE] = store_id


def store_id_of(db: Session) -> int:
    store_id = db.info.get(_STORE)
    if store_id is None:
        raise MissingStore("No store chosen for this session.")
    return store_id


def use_all_stores(db: Session) -> None:
    """For the rest of this session, see every store. Only for platform admins' requests."""
    db.info[_ALL] = True


@contextmanager
def all_stores(db: Session):
    """Turn store scoping off inside the block. Only for sign-in, start-up and platform tasks."""
    previous = db.info.get(_ALL, False)
    db.info[_ALL] = True
    try:
        yield db
    finally:
        db.info[_ALL] = previous


def _scoped(mapper) -> bool:
    return mapper is not None and issubclass(mapper.class_, StoreScoped)


@event.listens_for(Session, "do_orm_execute")
def _limit_to_store(state) -> None:
    if not (state.is_select or state.is_update or state.is_delete):
        return
    # Lazy and column loads inherit the criteria from the query that loaded their parent.
    if state.is_column_load or state.is_relationship_load:
        return
    if state.session.info.get(_ALL):
        return
    store_id = state.session.info.get(_STORE)
    if store_id is None:
        if any(_scoped(mapper) for mapper in state.all_mappers):
            raise MissingStore("A store-owned table was queried before the store was known.")
        return
    state.statement = state.statement.options(
        with_loader_criteria(StoreScoped, lambda cls: cls.store_id == store_id, include_aliases=True)
    )


@event.listens_for(Session, "before_flush")
def _stamp_store(session: Session, _context, _instances) -> None:
    if session.info.get(_ALL) and session.info.get(_STORE) is None:
        for obj in session.new:
            if isinstance(obj, StoreScoped) and obj.store_id is None:
                raise MissingStore(f"New {type(obj).__name__} has no store.")
        return
    store_id = session.info.get(_STORE)
    for obj in session.new:
        if not isinstance(obj, StoreScoped):
            continue
        if store_id is None and obj.store_id is None:
            raise MissingStore(f"New {type(obj).__name__} has no store.")
        if obj.store_id is None:
            obj.store_id = store_id
        elif store_id is not None and obj.store_id != store_id:
            raise MissingStore(f"New {type(obj).__name__} belongs to another store.")
    if store_id is not None:
        for obj in list(session.dirty) + list(session.deleted):
            if isinstance(obj, StoreScoped) and obj.store_id != store_id:
                raise MissingStore(f"{type(obj).__name__} #{getattr(obj, 'id', '?')} belongs to another store.")
