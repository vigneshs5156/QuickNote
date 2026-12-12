import { useLayoutEffect, useRef } from 'react';
import Icon from '../Icon';

/** Modal dialog on the native <dialog> element: focus trap, Esc to close and backdrop for free. */
export default function Dialog({ open, title, onClose, children, footer, wide = false, className = '' }) {
  const ref = useRef(null);

  // Layout effect: open/close in the same commit, so the page is never left inert (blocking a
  // barcode scanner) between closing a dialog and the next keystroke.
  useLayoutEffect(() => {
    const dialog = ref.current;
    if (open && !dialog.open) {
      dialog.showModal();
      // showModal() focuses the first button (the ×). Prefer a marked element, else the first field.
      const target = dialog.querySelector('[data-autofocus]') || dialog.querySelector('.dialog-body input:not([type="checkbox"]), .dialog-body select');
      target?.focus();
    }
    if (!open && dialog.open) {
      dialog.close();
      // A caret left inside the closed dialog would swallow the next keystrokes (e.g. a barcode scan).
      window.getSelection()?.removeAllRanges();
    }
  }, [open]);

  return (
    <dialog ref={ref} className={`app-dialog ${wide ? 'is-wide' : ''} ${className}`} onClose={onClose} aria-label={title}>
      {open && (
        <>
          <div className="dialog-header">
            <h2>{title}</h2>
            <button type="button" className="icon-button" onClick={onClose} aria-label="Close"><Icon name="close" size={18} /></button>
          </div>
          <div className="dialog-body">{children}</div>
          {footer && <div className="dialog-footer">{footer}</div>}
        </>
      )}
    </dialog>
  );
}
