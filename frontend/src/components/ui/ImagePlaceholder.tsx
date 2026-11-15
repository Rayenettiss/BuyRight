interface ImagePlaceholderProps {
  /** File name expected under public/images, for example "logo.svg". */
  fileName: string;
  /** Show only the file name (for small slots such as the logo). */
  compact?: boolean;
  className?: string;
}

/**
 * Stand-in for an image file that is not in the repo yet. Once
 * public/images/<fileName> exists, replace the usage with next/image
 * (see public/images/README.md).
 */
export function ImagePlaceholder({ fileName, compact = false, className = "" }: ImagePlaceholderProps) {
  return (
    <div
      role="img"
      aria-label={`Placeholder for public/images/${fileName}`}
      title={`public/images/${fileName}`}
      className={`flex flex-col items-center justify-center gap-1 overflow-hidden rounded-sm border border-dashed border-line bg-selected p-2 text-center text-ink-secondary ${className}`}
    >
      <span className="text-label font-semibold break-all">{fileName}</span>
      {compact ? null : (
        <span className="text-small break-all text-muted">{`public/images/${fileName}`}</span>
      )}
    </div>
  );
}
