import { forwardRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type TextareaHTMLAttributes, type SelectHTMLAttributes, type ReactNode, type FC } from 'react'
import { X, Loader2 } from 'lucide-react'

// ============================================================
// BUTTON COMPONENTS
// ============================================================

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'accent' | 'outline' | 'ghost' | 'error' | 'success'
  size?: 'xs' | 'sm' | 'md' | 'lg' | 'xl'
  fullWidth?: boolean
  loading?: boolean
  icon?: ReactNode
  iconPosition?: 'left' | 'right'
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ variant = 'primary', size = 'md', fullWidth = false, loading = false, icon, iconPosition = 'left', children, className = '', disabled, ...props }, ref) => {
    const variantClasses = {
      primary: 'btn-primary',
      secondary: 'btn-secondary',
      accent: 'btn-accent',
      outline: 'btn-outline',
      ghost: 'btn-ghost',
      error: 'btn-error',
      success: 'btn-success',
    }

    const sizeClasses = {
      xs: 'btn-xs',
      sm: 'btn-sm',
      md: 'btn-md',
      lg: 'btn-lg',
      xl: 'btn-xl',
    }

    const baseClasses = `btn ${variantClasses[variant]} ${sizeClasses[size]} ${fullWidth ? 'btn-block' : ''} ${className}`

    return (
      <button
        ref={ref}
        className={baseClasses}
        disabled={disabled || loading}
        {...props}
      >
        {loading ? (
          <Loader2 size={16} className="animate-spin" aria-hidden="true" />
        ) : icon && iconPosition === 'left' ? (
          <span aria-hidden="true">{icon}</span>
        ) : null}
        {children}
        {icon && iconPosition === 'right' && !loading && <span aria-hidden="true">{icon}</span>}
      </button>
    )
  }
)
Button.displayName = 'Button'

// ============================================================
// INPUT COMPONENTS
// ============================================================

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string
  error?: string
  hint?: string
  size?: 'sm' | 'md' | 'lg'
}

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ label, error, hint, size = 'md', className = '', id, ...props }, ref) => {
    const inputId = id || label?.toLowerCase().replace(/\s+/g, '-')

    const sizeClasses = {
      sm: 'form-input-sm',
      md: 'form-input-md',
      lg: 'form-input-lg',
    }

    return (
      <div className="form-group">
        {label && <label htmlFor={inputId} className="form-label">{label}</label>}
        <input
          ref={ref}
          id={inputId}
          className={`form-input ${sizeClasses[size]} ${error ? 'border-error' : ''} ${className}`}
          aria-invalid={error ? 'true' : 'false'}
          aria-describedby={error ? `${inputId}-error` : hint ? `${inputId}-hint` : undefined}
          {...props}
        />
        {error && <p id={`${inputId}-error`} className="form-error" role="alert">{error}</p>}
        {hint && !error && <p id={`${inputId}-hint`} className="form-hint">{hint}</p>}
      </div>
    )
  }
)
Input.displayName = 'Input'

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string
  error?: string
  hint?: string
  size?: 'sm' | 'md' | 'lg'
}

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ label, error, hint, size = 'md', className = '', id, ...props }, ref) => {
    const textareaId = id || label?.toLowerCase().replace(/\s+/g, '-')

    return (
      <div className="form-group">
        {label && <label htmlFor={textareaId} className="form-label">{label}</label>}
        <textarea
          ref={ref}
          id={textareaId}
          className={`form-textarea ${error ? 'border-error' : ''} ${className}`}
          aria-invalid={error ? 'true' : 'false'}
          aria-describedby={error ? `${textareaId}-error` : hint ? `${textareaId}-hint` : undefined}
          {...props}
        />
        {error && <p id={`${textareaId}-error`} className="form-error" role="alert">{error}</p>}
        {hint && !error && <p id={`${textareaId}-hint`} className="form-hint">{hint}</p>}
      </div>
    )
  }
)
Textarea.displayName = 'Textarea'

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: string
  error?: string
  hint?: string
  options: Array<{ value: string; label: string }>
  placeholder?: string
}

export const Select = forwardRef<HTMLSelectElement, SelectProps>(
  ({ label, error, hint, options, placeholder, className = '', id, ...props }, ref) => {
    const selectId = id || label?.toLowerCase().replace(/\s+/g, '-')

    return (
      <div className="form-group">
        {label && <label htmlFor={selectId} className="form-label">{label}</label>}
        <select
          ref={ref}
          id={selectId}
          className={`form-select ${error ? 'border-error' : ''} ${className}`}
          aria-invalid={error ? 'true' : 'false'}
          aria-describedby={error ? `${selectId}-error` : hint ? `${selectId}-hint` : undefined}
          {...props}
        >
          {placeholder && <option value="" disabled>{placeholder}</option>}
          {options.map((opt) => (
            <option key={opt.value} value={opt.value}>{opt.label}</option>
          ))}
        </select>
        {error && <p id={`${selectId}-error`} className="form-error" role="alert">{error}</p>}
        {hint && !error && <p id={`${selectId}-hint`} className="form-hint">{hint}</p>}
      </div>
    )
  }
)
Select.displayName = 'Select'

// ============================================================
// CARD COMPONENTS
// ============================================================

export interface CardProps {
  children: ReactNode
  className?: string
  hover?: boolean
  elevated?: boolean
  variant?: 'default' | 'blue' | 'orange' | 'teal'
  onClick?: () => void
}

export const Card: FC<CardProps> = ({
  children,
  className = '',
  hover = false,
  elevated = false,
  variant = 'default',
  onClick,
}) => {
  const variantClasses = {
    default: '',
    blue: 'card-blue',
    orange: 'card-orange',
    teal: 'card-teal',
  }

  const baseClasses = `card ${variantClasses[variant]} ${hover ? 'card-interactive' : ''} ${elevated ? 'card-elevated' : ''} ${className}`

  const Component = onClick ? 'button' : 'div'

  return (
    <Component className={baseClasses} onClick={onClick} type={onClick ? 'button' : undefined}>
      {children}
    </Component>
  )
}

export interface ProductCardProps {
  image: string
  name: string
  description?: string
  price: number
  originalPrice?: number
  discount?: number
  badge?: string
  onAddToCart: () => void
  onViewDetails?: () => void
  addingToCart?: boolean
  outOfStock?: boolean
}

export const ProductCard: FC<ProductCardProps> = ({
  image,
  name,
  description,
  price,
  originalPrice,
  discount,
  badge,
  onAddToCart,
  onViewDetails,
  addingToCart = false,
  outOfStock = false,
}) => {
  const hasDiscount = discount && discount > 0
  const showBadge = hasDiscount || badge
  
  return (
    <article className="product-card-new card card-interactive">
      <div className="product-card-image-wrap-new">
        {onViewDetails ? (
          <button
            type="button"
            className="product-card-view-btn"
            onClick={onViewDetails}
            aria-label={`View ${name} details`}
            style={{ width: '100%', height: '100%', padding: 0, border: 0, background: 'transparent' }}
          >
            <img
              src={image}
              alt={name}
              className="product-card-image-new"
              loading="lazy"
            />
          </button>
        ) : (
          <img
            src={image}
            alt={name}
            className="product-card-image-new"
            loading="lazy"
          />
        )}
        {showBadge && (
          <div className="product-card-badge-new">
            {hasDiscount ? (
              <span className="promo-badge-swing">{discount}% OFF</span>
            ) : (
              <span className="promo-badge-swing">{badge}</span>
            )}
          </div>
        )}
      </div>
      <div className="product-card-info-new">
        {onViewDetails ? (
          <h3 className="product-card-name-new">
            <button
              type="button"
              className="product-card-name-btn"
              onClick={onViewDetails}
            >
              {name}
            </button>
          </h3>
        ) : (
          <h3 className="product-card-name-new">{name}</h3>
        )}
        {description && <p className="product-card-description-new">{description}</p>}
        <div className="product-card-price-row-new">
          <strong className="product-card-price-new">{new Intl.NumberFormat('en-KE', { style: 'currency', currency: 'KES', maximumFractionDigits: 0 }).format(price)}</strong>
          {originalPrice && originalPrice > price && (
            <del className="product-card-original-price-new">{new Intl.NumberFormat('en-KE', { style: 'currency', currency: 'KES', maximumFractionDigits: 0 }).format(originalPrice)}</del>
          )}
          {hasDiscount && <span className="product-card-discount-new">{discount}% off</span>}
          {badge && !hasDiscount && <span className="product-card-discount-new">{badge}</span>}
        </div>
        <Button
          variant="primary"
          size="sm"
          fullWidth
          onClick={onAddToCart}
          disabled={outOfStock || addingToCart}
          loading={addingToCart}
        >
          {addingToCart ? 'Adding...' : outOfStock ? 'Out of Stock' : 'Add to Cart'}
        </Button>
      </div>
    </article>
  )
}

// ============================================================
// MODAL COMPONENTS
// ============================================================

export interface ModalProps {
  isOpen: boolean
  onClose: () => void
  title: string
  children: ReactNode
  size?: 'sm' | 'md' | 'lg' | 'xl' | 'full'
  showCloseButton?: boolean
}

export const Modal: FC<ModalProps> = ({
  isOpen,
  onClose,
  title,
  children,
  size = 'md',
  showCloseButton = true,
}) => {
  if (!isOpen) return null

  const sizeClasses = {
    sm: 'max-w-md',
    md: 'max-w-lg',
    lg: 'max-w-2xl',
    xl: 'max-w-4xl',
    full: 'max-w-full mx-4',
  }

  return (
    <div className="modal-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-labelledby="modal-title">
      <div className={`modal ${sizeClasses[size]}`} onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3 id="modal-title" className="modal-title">{title}</h3>
          {showCloseButton && (
            <button type="button" className="modal-close" onClick={onClose} aria-label="Close modal">
              <X size={20} />
            </button>
          )}
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  )
}

export interface ConfirmDialogProps {
  isOpen: boolean
  onClose: () => void
  onConfirm: () => void
  title: string
  message: string
  confirmText?: string
  cancelText?: string
  variant?: 'danger' | 'primary'
  loading?: boolean
}

export const ConfirmDialog: FC<ConfirmDialogProps> = ({
  isOpen,
  onClose,
  onConfirm,
  title,
  message,
  confirmText = 'Confirm',
  cancelText = 'Cancel',
  variant = 'primary',
  loading = false,
}) => {
  if (!isOpen) return null

  return (
    <div className="modal-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-labelledby="confirm-title">
      <div className="modal max-w-md" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3 id="confirm-title" className="modal-title">{title}</h3>
        </div>
        <div className="modal-body">
          <p className="modal-message">{message}</p>
        </div>
        <div className="modal-footer">
          <Button variant="ghost" onClick={onClose} disabled={loading}>{cancelText}</Button>
          <Button variant={variant === 'danger' ? 'error' : 'primary'} onClick={onConfirm} loading={loading}>
            {confirmText}
          </Button>
        </div>
      </div>
    </div>
  )
}

// ============================================================
// BADGE COMPONENT
// ============================================================

export interface BadgeProps {
  children: ReactNode
  variant?: 'primary' | 'accent' | 'success' | 'warning' | 'error' | 'neutral' | 'outline'
  className?: string
}

export const Badge: FC<BadgeProps> = ({ children, variant = 'neutral', className = '' }) => {
  const variantClasses = {
    primary: 'badge-primary',
    accent: 'badge-accent',
    success: 'badge-success',
    warning: 'badge-warning',
    error: 'badge-error',
    neutral: 'badge-neutral',
    outline: 'badge-outline',
  }

  return (
    <span className={`badge ${variantClasses[variant]} ${className}`}>
      {children}
    </span>
  )
}

// ============================================================
// LOADING & EMPTY STATES
// ============================================================

export interface LoadingStateProps {
  size?: 'sm' | 'md' | 'lg'
  message?: string
}

export const LoadingState: FC<LoadingStateProps> = ({ size = 'md', message = 'Loading…' }) => {
  const sizeClasses = {
    sm: 'w-6 h-6 border-2',
    md: 'w-8 h-8 border-3',
    lg: 'w-12 h-12 border-4',
  }

  return (
    <div className="flex flex-col items-center justify-center gap-4 p-8">
      <div className={`${sizeClasses[size]} border-primary border-t-transparent rounded-full animate-spin`} aria-hidden="true" />
      <p className="text-tertiary text-sm">{message}</p>
    </div>
  )
}

export interface EmptyStateProps {
  icon?: ReactNode
  title: string
  message?: string
  action?: { label: string; onClick: () => void }
}

export const EmptyState: FC<EmptyStateProps> = ({ icon, title, message, action }) => {
  return (
    <div className="empty-state card p-12 text-center">
      {icon && <div className="empty-state-icon mb-4 text-tertiary">{icon}</div>}
      <h3 className="text-lg font-medium mb-2">{title}</h3>
      {message && <p className="text-tertiary mb-6">{message}</p>}
      {action && <Button onClick={action.onClick}>{action.label}</Button>}
    </div>
  )
}

// ============================================================
// TABLE COMPONENTS
// ============================================================

export interface TableColumn<T> {
  key: string
  header: string
  render?: (item: T, index: number) => ReactNode
  className?: string
  width?: string
}

export interface TableProps<T> {
  columns: TableColumn<T>[]
  data: T[]
  keyField: string
  emptyMessage?: string
  loading?: boolean
  onRowClick?: (item: T) => void
  striped?: boolean
  hoverable?: boolean
}

export function Table<T>({
  columns,
  data,
  keyField,
  emptyMessage = 'No data available',
  loading = false,
  onRowClick,
  striped = true,
  hoverable = true,
}: TableProps<T>) {
  if (loading) {
    return <LoadingState message="Loading table data…" />
  }

  if (data.length === 0) {
    return <EmptyState title={emptyMessage} icon={<Package size={48} />} />
  }

  return (
    <div className="table-wrap overflow-x-auto">
      <table className="table w-full border-collapse">
        <thead>
          <tr className="table-header">
            {columns.map((col) => (
              <th key={col.key} className={`table-th ${col.className || ''}`} style={{ width: col.width }}>
                {col.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.map((item, index) => (
            <tr
              key={String(item[keyField as keyof T])}
              className={`table-row ${striped && index % 2 === 1 ? 'table-row-striped' : ''} ${hoverable ? 'table-row-hover' : ''} ${onRowClick ? 'cursor-pointer' : ''}`}
              onClick={() => onRowClick?.(item)}
            >
              {columns.map((col) => (
                <td key={col.key} className={`table-td ${col.className || ''}`}>
                  {col.render ? col.render(item, index) : String(item[col.key as keyof T] ?? '')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// ============================================================
// PAGE HEADER COMPONENT
// ============================================================

export interface PageHeaderProps {
  title: string
  subtitle?: string
  kicker?: string
  actions?: ReactNode
  breadcrumb?: Array<{ label: string; href?: string; onClick?: () => void }>
}

export const PageHeader: FC<PageHeaderProps> = ({
  title,
  subtitle,
  kicker,
  actions,
  breadcrumb,
}) => {
  return (
    <header className="page-header">
      {breadcrumb && (
        <nav className="breadcrumb" aria-label="Breadcrumb">
          <ol className="flex items-center gap-2 text-sm text-tertiary">
            {breadcrumb.map((item, index) => (
              <li key={item.label} className="flex items-center gap-2">
                {index > 0 && <span aria-hidden="true">/</span>}
                {item.href || item.onClick ? (
                  <a
                    href={item.href}
                    onClick={item.onClick}
                    className="hover:text-primary transition-colors"
                  >
                    {item.label}
                  </a>
                ) : (
                  <span className="text-primary font-medium">{item.label}</span>
                )}
              </li>
            ))}
          </ol>
        </nav>
      )}
      <div className="page-header-content">
        {kicker && <span className="section-kicker">{kicker}</span>}
        <h1 className="page-title">{title}</h1>
        {subtitle && <p className="page-subtitle">{subtitle}</p>}
      </div>
      {actions && <div className="page-header-actions">{actions}</div>}
    </header>
  )
}

// ============================================================
// SECTION COMPONENT
// ============================================================

export interface SectionProps {
  children: ReactNode
  className?: string
  padded?: boolean
}

export const Section: FC<SectionProps> = ({ children, className = '', padded = true }) => {
  return (
    <section className={`section ${padded ? 'p-6 md:p-8 lg:p-10' : ''} ${className}`}>
      {children}
    </section>
  )
}

// ============================================================
// TABS COMPONENT
// ============================================================

export interface TabsProps {
  value: string
  onValueChange: (value: string) => void
  children: ReactNode
  className?: string
}

export const Tabs: FC<TabsProps> = ({ value, onValueChange, children, className = '' }) => {
  return (
    <div className={`tabs ${className}`} data-value={value}>
      {React.Children.map(children, (child) => {
        if (!React.isValidElement(child)) return child
        return React.cloneElement(child, { value, onValueChange } as any)
      })}
    </div>
  )
}

export interface TabListProps {
  children: ReactNode
  className?: string
}

export const TabList: FC<TabListProps> = ({ children, className = '' }) => {
  return <div className={`tab-list ${className}`} role="tablist">{children}</div>
}

export interface TabTriggerProps {
  value: string
  children: ReactNode
  className?: string
  disabled?: boolean
}

export const TabTrigger: FC<TabTriggerProps> = ({ value, children, className = '', disabled = false, ...props }) => {
  const isActive = props['data-value'] === value
  return (
    <button
      role="tab"
      aria-selected={isActive}
      aria-controls={`panel-${value}`}
      id={`tab-${value}`}
      disabled={disabled}
      className={`tab-trigger ${isActive ? 'active' : ''} ${className}`}
      onClick={() => !disabled && props.onValueChange(value)}
      {...props}
    >
      {children}
    </button>
  )
}

export interface TabContentProps {
  value: string
  children: ReactNode
  className?: string
}

export const TabContent: FC<TabContentProps> = ({ value, children, className = '', ...props }) => {
  const isActive = props['data-value'] === value
  return (
    <div
      role="tabpanel"
      id={`panel-${value}`}
      aria-labelledby={`tab-${value}`}
      hidden={!isActive}
      className={`tab-content ${className}`}
      {...props}
    >
      {children}
    </div>
  )
}

// ============================================================
// CONTAINER COMPONENT
// ============================================================

export interface ContainerProps {
  children: ReactNode
  size?: 'narrow' | 'default' | 'wide' | 'full'
  className?: string
}

export const Container: FC<ContainerProps> = ({ children, size = 'default', className = '' }) => {
  const sizeClasses = {
    narrow: 'container-narrow',
    default: '',
    wide: 'container-wide',
    full: '',
  }

  return (
    <div className={`container ${sizeClasses[size]} ${className}`}>
      {children}
    </div>
  )
}

// Import Package icon for EmptyState
import { Package } from 'lucide-react'

// Re-export PaymentSuccessAnimation
export { PaymentSuccessAnimation } from './PaymentSuccessAnimation'
export type { PaymentSuccessAnimationProps, PaymentAnimationStatus, PaymentAnimationFormat } from './PaymentSuccessAnimation'

// Re-export CheckoutPrintingAnimation
export { CheckoutPrintingAnimation } from './CheckoutPrintingAnimation'
export type { CheckoutPrintingAnimationProps, CheckoutPrintingStatus } from './CheckoutPrintingAnimation'