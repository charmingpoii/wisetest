interface BrandLogoProps {
  size?: number;
  showText?: boolean;
  text?: string;
  color?: string;
  className?: string;
}

export default function BrandLogo({
  size = 32,
  showText = true,
  text = '智能测试平台',
  color,
  className,
}: BrandLogoProps) {
  const primary = color || '#60a5fa';
  return (
    <div className={className} style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
      <svg
        width={size}
        height={size}
        viewBox="0 0 32 32"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        style={{ flexShrink: 0 }}
      >
        <rect width="32" height="32" rx="8" fill={primary} fillOpacity="0.12" />
        <path
          d="M10 7C10 5.89543 10.8954 5 12 5H20C21.1046 5 22 5.89543 22 7V9C22 10.1046 21.1046 11 20 11H12C10.8954 11 10 10.1046 10 9V7Z"
          fill={primary}
          fillOpacity="0.4"
        />
        <rect x="13" y="11" width="6" height="13" rx="3" fill={primary} />
        <circle cx="16" cy="23" r="2" fill={primary} />
      </svg>
      {showText && (
        <span
          style={{
            fontSize: size * 0.5625,
            fontWeight: 600,
            whiteSpace: 'nowrap',
            color: color || 'inherit',
          }}
        >
          {text}
        </span>
      )}
    </div>
  );
}
