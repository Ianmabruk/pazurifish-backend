import {
  createContext,
  forwardRef,
  useContext,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type InputHTMLAttributes,
  type TextareaHTMLAttributes,
  type SelectHTMLAttributes,
  type ReactNode,
  type FC,
  useMemo,
  useState,
} from 'react'
import { X, Loader2, ChevronDown, Plus, ShoppingBag, Home, Package, Gift, Tag, Search } from 'lucide-react'
import { StorefrontImage, type Product } from '../storefront/shared'

// ============================================================
// PRODUCT CATALOG SECTION - Reference Implementation
// ============================================================

export interface ProductCatalogSectionProps {
  categories: string[]
  products: Product[]
  onAddToCart: (product: Product) => void
  onViewDetails?: (product: Product) => void
  showSort?: boolean
  defaultSort?: 'default' | 'price-asc' | 'price-desc' | 'title-asc'
  id?: string
  className?: string
  loading?: boolean
  skeletonCount?: number
  headingText?: string | null
  showDescriptions?: boolean
  discountBadge?: (product: Product) => string | undefined
  uppercaseTitles?: boolean
}

export const ProductCatalogSection: FC<ProductCatalogSectionProps> = ({
  categories = ['All Products'],
  products = [],
  onAddToCart,
  onViewDetails,
  showSort = true,
  defaultSort = 'default',
  id,
  className = '',
  loading = false,
  skeletonCount = 8,
  headingText = 'Featured Products',
  showDescriptions = false,
  discountBadge,
  uppercaseTitles = true,
}) => {
  const [activeCategory, setActiveCategory] = useState(categories[0] || 'All Products')
  const [sortBy, setSortBy] = useState(defaultSort)

  const visibleProducts = useMemo(() => {
    const filtered =
      activeCategory === 'All Products' || activeCategory === categories[0]
        ? [...products]
        : products.filter(
            (item) => item.category?.toLowerCase() === activeCategory.toLowerCase()
          )

    if (sortBy === 'price-asc') {
      filtered.sort((a, b) => (a.selling_price ?? a.price ?? 0) - (b.selling_price ?? b.price ?? 0))
    } else if (sortBy === 'price-desc') {
      filtered.sort((a, b) => (b.selling_price ?? b.price ?? 0) - (a.selling_price ?? a.price ?? 0))
    } else if (sortBy === 'title-asc') {
      filtered.sort((a, b) => a.name.localeCompare(b.name))
    }

    return filtered
  }, [products, activeCategory, sortBy])

  if (loading) {
    return (
      <section id={id} className={`product-catalog-section ${className}`.trim()} aria-label="Product catalog" aria-busy="true">
        {headingText ? <h2 className="featured-products-heading">{headingText}</h2> : null}
        <div className="product-catalog-toolbar">
          <div role="tablist" aria-label="Product categories" className="product-category-tabs">
            {categories.map((category) => {
              const isActive = activeCategory === category
              return (
                <button
                  key={category}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => setActiveCategory(category)}
                  className={`product-category-tab ${isActive ? 'active' : ''}`}
                  disabled
                >
                  {category}
                </button>
              )
            })}
          </div>
        </div>
        <div className="product-catalog-grid category-product-grid">
          {Array.from({ length: skeletonCount }, (_, i) => (
            <article key={`skeleton-${i}`} className="product-catalog-card skeleton">
              <div className="product-catalog-image-wrap">
                <div className="skeleton-image" aria-hidden="true" />
              </div>
              <div className="skeleton-text" style={{ height: '24px', width: '60%', margin: '12px 0 8px' }} aria-hidden="true" />
              <div className="skeleton-text" style={{ height: '16px', width: '40%' }} aria-hidden="true" />
              <div className="skeleton-text" style={{ height: '16px', width: '30%' }} aria-hidden="true" />
              <div className="skeleton-button" style={{ height: '40px', width: '100%' }} aria-hidden="true" />
            </article>
          ))}
        </div>
      </section>
    )
  }

  return (
    <section id={id} className={`product-catalog-section ${className}`.trim()} aria-label="Product catalog">
      {headingText ? <h2 className="featured-products-heading">{headingText}</h2> : null}
      <div className="product-catalog-toolbar">
        <div role="tablist" aria-label="Product categories" className="product-category-tabs">
          {categories.map((category) => {
            const isActive = activeCategory === category
            return (
              <button
                key={category}
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => setActiveCategory(category)}
                className={`product-category-tab ${isActive ? 'active' : ''}`}
              >
                {category}
              </button>
            )
          })}
        </div>

        {showSort && (
          <label className="product-sort-label">
            <span className="sr-only">Sort products</span>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
              className="product-sort-select"
            >
              <option value="default">Default sorting</option>
              <option value="price-asc">Price: low to high</option>
              <option value="price-desc">Price: high to low</option>
              <option value="title-asc">Name: A to Z</option>
            </select>
          </label>
        )}
      </div>

      {visibleProducts.length === 0 ? (
        <div className="product-catalog-empty">
          <p>No products found in this category.</p>
        </div>
      ) : (
        <div className="product-catalog-grid category-product-grid">
          {visibleProducts.map((item) => {
            const listedPrice = Number(item.selling_price ?? item.price ?? 0)
            const discountPrice = Number(item.discount_price)
            const hasDiscount = Number.isFinite(discountPrice) && discountPrice > 0 && discountPrice < listedPrice
            const currentPrice = hasDiscount ? discountPrice : listedPrice
            const originalPrice = hasDiscount ? listedPrice : undefined

            return (
              <article key={item.id} className="product-catalog-card">
                <div className="product-catalog-image-wrap">
                  {discountBadge?.(item) ? (
                    <span className="offers-card-discount-badge" aria-label={`${discountBadge(item)} discount`}>
                      {discountBadge(item)}
                    </span>
                  ) : null}
                  {onViewDetails ? (
                    <button
                      type="button"
                      className="product-catalog-view-btn"
                      onClick={() => onViewDetails?.(item)}
                      aria-label={`View ${item.name}`}
                      style={{ width: '100%', height: '100%', padding: 0, border: 0, background: 'transparent' }}
                    >
                      <StorefrontImage
                        source={item.image_url || item.image}
                        alt={item.name}
                        className="product-catalog-image"
                        loading="lazy"
                        sizes="(max-width: 760px) 90vw, (max-width: 1024px) 45vw, 30vw"
                      />
                    </button>
                  ) : (
                    <StorefrontImage
                      source={item.image_url || item.image}
                      alt={item.name}
                      className="product-catalog-image"
                      loading="lazy"
                      sizes="(max-width: 760px) 90vw, (max-width: 1024px) 45vw, 30vw"
                    />
                  )}
                </div>

                <h3 className="product-catalog-title">{uppercaseTitles ? item.name.toUpperCase() : item.name}</h3>
                {showDescriptions && item.description ? (
                  <p className="offers-card-description">{item.description}</p>
                ) : null}

                <div className="product-catalog-price-row">
                  {hasDiscount ? (
                    <>
                      <span className="product-catalog-original-price">
                        KSh {originalPrice?.toLocaleString()}
                      </span>
                      <span className="product-catalog-sale-price">
                        KSh {currentPrice.toLocaleString()}
                      </span>
                    </>
                  ) : (
                    <span className="product-catalog-price">
                      KSh {currentPrice.toLocaleString()}
                    </span>
                  )}
                </div>

                <button
                  type="button"
                  className="product-catalog-add-btn"
                  onClick={() => onAddToCart(item)}
                  disabled={item.is_available === false || Number(item.stock_quantity ?? 0) <= 0}
                >
                  Add to Cart
                </button>
              </article>
            )
          })}
        </div>
      )}
    </section>
  )
}

// ============================================================
// FLOATING MOBILE NAVIGATION - Full Width Implementation
// ============================================================

export interface FloatingMobileNavItem {
  id: string
  label: string
  icon: ReactNode
  badge?: number
  href?: string
  onClick?: () => void
}

export interface FloatingMobileNavProps {
  items: FloatingMobileNavItem[]
  activeId: string
  onSelect: (id: string) => void
}

export const FloatingMobileNav: FC<FloatingMobileNavProps> = ({
  items = [],
  activeId,
  onSelect,
}) => {
  return (
    <nav
      className="floating-mobile-nav"
      aria-label="Mobile bottom navigation"
    >
      <div className="floating-mobile-nav-inner">
        <div className="floating-mobile-nav-pill">
          {items.map((item) => {
            const isActive = item.id === activeId
            return (
              <button
                key={item.id}
                type="button"
                aria-label={item.badge === undefined
                  ? item.label
                  : `${item.label}, ${item.badge} ${item.badge === 1 ? 'item' : 'items'}`}
                aria-current={isActive ? 'page' : undefined}
                onClick={() => onSelect(item.id)}
                className={`floating-mobile-nav-item ${isActive ? 'active' : ''}`}
              >
                <span className="floating-mobile-nav-icon" aria-hidden="true">
                  {item.icon}
                  {item.badge !== undefined && (
                    <span className="floating-mobile-nav-badge">{item.badge > 99 ? '99+' : item.badge}</span>
                  )}
                </span>
                <span className="floating-mobile-nav-label">{item.label}</span>
              </button>
            )
          })}
        </div>
      </div>
    </nav>
  )
}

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

export interface InputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'size'> {
  label?: string
  error?: string
  hint?: string
  size?: 'sm' | 'md' | 'lg'
  endIcon?: ReactNode
}

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ label, error, hint, size = 'md', className = '', id, endIcon, ...props }, ref) => {
    const inputId = id || label?.toLowerCase().replace(/\s+/g, '-')

    const sizeClasses = {
      sm: 'form-input-sm',
      md: 'form-input-md',
      lg: 'form-input-lg',
    }

    return (
      <div className="form-group">
        {label && <label htmlFor={inputId} className="form-label">{label}</label>}
        <div className={endIcon ? 'input-with-end-icon' : undefined}>
          <input
            ref={ref}
            id={inputId}
            className={`form-input ${sizeClasses[size]} ${error ? 'border-error' : ''} ${endIcon ? 'has-end-icon' : ''} ${className}`}
            aria-invalid={error ? 'true' : 'false'}
            aria-describedby={error ? `${inputId}-error` : hint ? `${inputId}-hint` : undefined}
            {...props}
          />
          {endIcon && <span className="input-end-icon">{endIcon}</span>}
        </div>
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
  description?: string
  action?: { label: string; onClick: () => void }
}

export const EmptyState: FC<EmptyStateProps> = ({ icon, title, message, description, action }) => {
  return (
    <div className="empty-state card p-12 text-center">
      {icon && <div className="empty-state-icon mb-4 text-tertiary">{icon}</div>}
      <h3 className="text-lg font-medium mb-2">{title}</h3>
      {(message || description) && <p className="text-tertiary mb-6">{message || description}</p>}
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

export interface TabsProps extends HTMLAttributes<HTMLDivElement> {
  value: string
  onValueChange: (value: string) => void
}

interface TabsContextValue {
  value: string
  onValueChange: (value: string) => void
}

const TabsContext = createContext<TabsContextValue | null>(null)

const useTabsContext = () => {
  const context = useContext(TabsContext)
  if (!context) throw new Error('Tabs components must be used within a Tabs component.')
  return context
}

export const Tabs: FC<TabsProps> = ({
  value,
  onValueChange,
  children,
  className = '',
  ...props
}) => {
  return (
    <TabsContext.Provider value={{ value, onValueChange }}>
      <div {...props} className={`tabs ${className}`} data-value={value}>
        {children}
      </div>
    </TabsContext.Provider>
  )
}

export type TabListProps = HTMLAttributes<HTMLDivElement>

export const TabList: FC<TabListProps> = ({ children, className = '', ...props }) => {
  return <div {...props} className={`tab-list ${className}`} role="tablist">{children}</div>
}

export interface TabTriggerProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'value'> {
  value: string
}

export const TabTrigger: FC<TabTriggerProps> = ({
  value,
  children,
  className = '',
  disabled = false,
  onClick,
  type,
  ...props
}) => {
  const tabs = useTabsContext()
  const isActive = tabs.value === value

  return (
    <button
      {...props}
      type={type ?? 'button'}
      role="tab"
      aria-selected={isActive}
      aria-controls={`panel-${value}`}
      id={`tab-${value}`}
      disabled={disabled}
      className={`tab-trigger ${isActive ? 'active' : ''} ${className}`}
      onClick={(event) => {
        onClick?.(event)
        if (!disabled && !event.defaultPrevented) tabs.onValueChange(value)
      }}
    >
      {children}
    </button>
  )
}

export interface TabContentProps extends Omit<HTMLAttributes<HTMLDivElement>, 'value'> {
  value: string
}

export const TabContent: FC<TabContentProps> = ({ value, children, className = '', ...props }) => {
  const tabs = useTabsContext()
  const isActive = tabs.value === value

  return (
    <div
      {...props}
      role="tabpanel"
      id={`panel-${value}`}
      aria-labelledby={`tab-${value}`}
      hidden={!isActive}
      className={`tab-content ${className}`}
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

// Re-export PaymentSuccessAnimation
export { PaymentSuccessAnimation } from './PaymentSuccessAnimation'
export type { PaymentSuccessAnimationProps, PaymentAnimationStatus, PaymentAnimationFormat } from './PaymentSuccessAnimation'

// Re-export CheckoutPrintingAnimation
export { CheckoutPrintingAnimation } from './CheckoutPrintingAnimation'
export type { CheckoutPrintingAnimationProps, CheckoutPrintingStatus } from './CheckoutPrintingAnimation'