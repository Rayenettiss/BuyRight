interface FormAlertProps {
  message: string;
}

export function FormAlert({ message }: FormAlertProps) {
  return (
    <div
      role="alert"
      className="rounded-sm border border-ink bg-surface px-4 py-3 text-small font-medium text-ink"
    >
      {message}
    </div>
  );
}
