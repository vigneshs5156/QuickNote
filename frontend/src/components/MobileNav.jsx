import { useState } from 'react';
import Dialog from './ui/Dialog';
import Icon from './Icon';
import { roleLabel } from '../lib/format';

const PRIMARY = ['pos', 'bills', 'dashboard', 'products']; // the daily pages; the rest are under More

/** Phones: a labelled tab bar at the bottom of the screen, in place of the header's row of icons. */
export default function MobileNav({ pages, pageId, user, onSignOut }) {
  const [open, setOpen] = useState(false);
  const tabs = pages.filter((page) => PRIMARY.includes(page.id));
  const more = pages.filter((page) => !PRIMARY.includes(page.id));
  const inMore = more.some((page) => page.id === pageId);
  const current = (page) => (page.id === pageId ? 'page' : undefined);

  return (
    <>
      <nav className="tab-bar" aria-label="Main">
        {tabs.map((page) => (
          <a key={page.id} href={`#/${page.id}`} aria-current={current(page)}>
            <span className="tab-icon"><Icon name={page.icon} size={21} /></span>{page.label}
          </a>
        ))}
        <button type="button" className={inMore ? 'is-current' : undefined} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(true)}>
          <span className="tab-icon"><Icon name="grid" size={21} /></span>More
        </button>
      </nav>
      <Dialog open={open} title="More" onClose={() => setOpen(false)} className="more-sheet">
        <nav className="more-grid" aria-label="More pages">
          {more.map((page) => (
            <a key={page.id} href={`#/${page.id}`} aria-current={current(page)} onClick={() => setOpen(false)}>
              <span className="more-icon"><Icon name={page.icon} size={22} /></span>{page.label}
            </a>
          ))}
        </nav>
        <div className="more-account">
          <span><strong>{user.full_name}</strong><small>{roleLabel[user.role]}</small></span>
          <button type="button" className="secondary-button" onClick={onSignOut}><Icon name="logout" size={17} /> Sign out</button>
        </div>
      </Dialog>
    </>
  );
}
