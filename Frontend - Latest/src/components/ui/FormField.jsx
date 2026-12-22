import React from 'react';
import Select from './Select';

export default function FormField({
  label,
  id,
  type = 'text',
  value,
  onChange,
  placeholder,
  required = false,
  disabled = false,
  helperText,
  error,
  options = [], // for type === 'select'
  rows = 3, // for type === 'textarea'
  className = '',
  ...props
}) {
  const baseInputStyles = `w-full rounded-md border text-xs sm:text-sm px-3.5 py-2.5 text-slate-900 bg-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-[#f26522] focus:border-transparent transition disabled:bg-slate-100 disabled:text-slate-500 ${
    error ? 'border-rose-300 focus:ring-rose-500' : 'border-slate-300'
  }`;

  return (
    <div className={`space-y-1 ${className}`}>
      {label && (
        <label htmlFor={id} className="block text-xs font-extrabold text-slate-800">
          {label} {required && <span className="text-rose-500">*</span>}
        </label>
      )}

      {type === 'select' ? (
        <Select
          id={id}
          value={value}
          onChange={onChange}
          disabled={disabled}
          required={required}
          className={baseInputStyles}
          {...props}
        >
          {options.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </Select>
      ) : type === 'textarea' ? (
        <textarea
          id={id}
          rows={rows}
          value={value}
          onChange={onChange}
          placeholder={placeholder}
          disabled={disabled}
          required={required}
          className={baseInputStyles}
          {...props}
        />
      ) : (
        <input
          id={id}
          type={type}
          value={value}
          onChange={onChange}
          placeholder={placeholder}
          disabled={disabled}
          required={required}
          className={baseInputStyles}
          {...props}
        />
      )}

      {error && <p className="text-[11px] text-rose-600 font-medium">{error}</p>}
      {helperText && !error && <p className="text-[11px] text-slate-400">{helperText}</p>}
    </div>
  );
}
