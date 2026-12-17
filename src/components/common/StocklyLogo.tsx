import { useId } from 'react';

interface StocklyMarkProps {
  /** Pixel/CSS class sizing for the geometric emblem itself. */
  className?: string;
}

/**
 * Original geometric STOCKLY emblem combining stacked inventory layers
 * with an ascending upward-growth apex in an electric violet gradient.
 */
export function StocklyMark({ className = 'h-7 w-7' }: StocklyMarkProps) {
  const uid = useId().replace(/:/g, '');
  const baseGradId = `${uid}-base`;
  const midGradId = `${uid}-mid`;
  const apexGradId = `${uid}-apex`;

  return (
    <svg
      viewBox="0 0 48 48"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={baseGradId} x1="9" y1="43" x2="39" y2="33" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#5241D8" />
          <stop offset="100%" stopColor="#7462F2" />
        </linearGradient>
        <linearGradient id={midGradId} x1="9" y1="35" x2="39" y2="25" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#6655E8" />
          <stop offset="100%" stopColor="#9484FA" />
        </linearGradient>
        <linearGradient id={apexGradId} x1="11" y1="25" x2="37" y2="6" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#7F6EF6" />
          <stop offset="55%" stopColor="#A99BFF" />
          <stop offset="100%" stopColor="#DDD6FE" />
        </linearGradient>
      </defs>

      {/* Bottom inventory layer */}
      <path
        d="M9 33L24 39.4L39 33V36.9L24 43.3L9 36.9V33Z"
        fill={`url(#${baseGradId})`}
      />

      {/* Middle inventory layer */}
      <path
        d="M9 25.2L24 31.6L39 25.2V29.1L24 35.5L9 29.1V25.2Z"
        fill={`url(#${midGradId})`}
      />

      {/* Top inventory prism seated inside the stack */}
      <path
        d="M14.5 19.8L24 15.6L33.5 19.8L24 24L14.5 19.8Z"
        fill={`url(#${apexGradId})`}
        fillOpacity="0.92"
      />

      {/* Ascending upward-growth chevron */}
      <path
        d="M24 5.5L39 17.3L35.4 20.1L24 11.1L12.6 20.1L9 17.3L24 5.5Z"
        fill={`url(#${apexGradId})`}
      />
    </svg>
  );
}

interface StocklyLogoProps {
  size?: 'sm' | 'md' | 'hero';
  showWordmark?: boolean;
  subtitle?: string;
  className?: string;
}

const SIZE_STYLES = {
  sm: {
    container: 'h-8 w-8 rounded-xl',
    mark: 'h-[19px] w-[19px]',
    gap: 'gap-2.5',
    wordmark: 'text-[14px] font-semibold tracking-tight',
    subtitle: 'text-[10px] font-medium text-[#7C849E]',
  },
  md: {
    container: 'h-9 w-9 rounded-xl',
    mark: 'h-[22px] w-[22px]',
    gap: 'gap-3',
    wordmark: 'text-[15px] font-semibold tracking-tight',
    subtitle: 'text-[11px] font-medium text-[#7C849E]',
  },
  hero: {
    container:
      'h-12 w-12 rounded-2xl sm:h-14 sm:w-14 lg:h-16 lg:w-16 shadow-[0_12px_34px_rgba(102,85,232,0.34)]',
    mark: 'h-7 w-7 sm:h-8 sm:w-8 lg:h-9 lg:w-9',
    gap: 'gap-3.5 sm:gap-4',
    wordmark:
      'text-2xl font-bold tracking-[0.06em] sm:text-3xl lg:text-[2.45rem]',
    subtitle: 'text-xs font-medium text-[#A99BFF]',
  },
} as const;

/**
 * Consistent STOCKLY logo lockup pairing the geometric mark badge
 * with the white STOCKLY wordmark across authentication and app chrome.
 */
export function StocklyLogo({
  size = 'md',
  showWordmark = true,
  subtitle,
  className = '',
}: StocklyLogoProps) {
  const styles = SIZE_STYLES[size];

  return (
    <div className={`flex items-center ${styles.gap} ${className}`}>
      <div
        className={`flex shrink-0 items-center justify-center border border-[#8E7CFF]/40 bg-gradient-to-br from-[#161D3A]/95 via-[#10162E]/95 to-[#0B1020]/95 backdrop-blur-md ${styles.container}`}
      >
        <StocklyMark className={styles.mark} />
      </div>
      {showWordmark && (
        <div className="min-w-0 leading-tight">
          <div className={`truncate leading-none text-white ${styles.wordmark}`}>
            STOCKLY
          </div>
          {subtitle && (
            <div className={`mt-1 truncate ${styles.subtitle}`}>{subtitle}</div>
          )}
        </div>
      )}
    </div>
  );
}
