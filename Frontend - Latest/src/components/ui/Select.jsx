import React, { useMemo } from 'react';
import { Dropdown } from 'primereact/dropdown';

/**
 * Searchable drop-down that replaces a native <select> one for one.
 *
 *   <Select value={v} onChange={(e) => setV(e.target.value)} className="...">
 *     <option value="">All</option>
 *     {list.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
 *   </Select>
 *
 * - Children are the same <option> / <optgroup> elements a <select> takes.
 * - onChange gets a native-like event: e.target.value is always a string, as with <select>.
 * - Every list has a search box at the top (pass filter={false} to turn it off).
 */

const textOf = (node) => {
  if (node === null || node === undefined || typeof node === 'boolean') return '';
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(textOf).join('');
  if (React.isValidElement(node)) return textOf(node.props.children);
  return '';
};

// Walks <option>, <optgroup>, fragments, arrays and conditionals.
function collect(children, out) {
  React.Children.forEach(children, (child) => {
    if (!React.isValidElement(child)) return;
    if (child.type === React.Fragment) { collect(child.props.children, out); return; }
    if (child.type === 'optgroup') {
      const items = [];
      collect(child.props.children, items);
      out.push({ group: true, label: child.props.label ?? '', items, disabled: !!child.props.disabled });
      return;
    }
    if (child.type === 'option') {
      const label = textOf(child.props.children);
      const value = child.props.value !== undefined && child.props.value !== null ? String(child.props.value) : label;
      out.push({ label, value, disabled: !!child.props.disabled, hidden: !!child.props.hidden });
    }
  });
}

export function parseOptions(children) {
  const raw = [];
  collect(children, raw);
  const grouped = raw.some((o) => o.group);
  if (!grouped) return { grouped: false, options: raw.filter((o) => !o.hidden) };
  // Dropdown cannot mix loose options and groups: put loose ones into an unnamed group.
  const groups = [];
  let loose = null;
  raw.forEach((o) => {
    if (o.group) { loose = null; groups.push({ ...o, items: o.items.filter((i) => !i.hidden).map((i) => ({ ...i, disabled: i.disabled || o.disabled })) }); }
    else if (!o.hidden) { if (!loose) { loose = { group: true, label: '', items: [] }; groups.push(loose); } loose.items.push(o); }
  });
  return { grouped: true, options: groups };
}

export default function Select({
  value, onChange, children, options: optionsProp, className = '', disabled, id, name, title, style,
  placeholder, filter = true, required, 'aria-label': ariaLabel, onBlur, onFocus, panelClassName = '', ...rest
}) {
  const { grouped, options } = useMemo(
    () => (optionsProp
      ? { grouped: false, options: optionsProp.map((o) => ({ label: String(o.label), value: String(o.value), disabled: !!o.disabled })) }
      : parseOptions(children)),
    [children, optionsProp],
  );
  const strValue = value === null || value === undefined ? '' : String(value);
  const flat = grouped ? options.flatMap((g) => g.items) : options;
  const matched = flat.some((o) => o.value === strValue);
  // A native <select> whose value matches nothing shows its first option; do the same.
  const shownPlaceholder = placeholder ?? (matched ? undefined : flat[0]?.label);

  const handle = (e) => {
    if (!onChange) return;
    const v = e.value === null || e.value === undefined ? '' : String(e.value);
    const target = { value: v, name, id };
    onChange({
      target, currentTarget: target, value: v, originalEvent: e.originalEvent,
      preventDefault: () => e.originalEvent?.preventDefault?.(), stopPropagation: () => e.originalEvent?.stopPropagation?.(),
    });
  };

  return (
    <Dropdown
      {...rest}
      inputId={id}
      name={name}
      value={matched ? strValue : null}
      onChange={handle}
      onBlur={onBlur}
      onFocus={onFocus}
      options={options}
      optionLabel="label"
      optionValue="value"
      optionDisabled="disabled"
      optionGroupLabel={grouped ? 'label' : undefined}
      optionGroupChildren={grouped ? 'items' : undefined}
      filter={filter && flat.length > 0}
      filterBy="label"
      filterPlaceholder="Search…"
      resetFilterOnHide
      emptyFilterMessage="No matches"
      emptyMessage="No options"
      placeholder={shownPlaceholder}
      disabled={disabled}
      required={required}
      ariaLabel={ariaLabel}
      title={title}
      style={style}
      className={`app-select ${className}`}
      panelClassName={`app-select-panel ${panelClassName}`}
    />
  );
}
