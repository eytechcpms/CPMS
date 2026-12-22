import { createPortal } from 'react-dom';

/** Draws a popup at the top level of the page, so no page header, sidebar or clipped container can sit over it. */
export default function Portal({ children }) {
  return createPortal(children, document.body);
}
