interface FormAlertProps {
  message: string;
}

export function FormAlert({ message }: FormAlertProps) {
  return (
    <div
      role="alert"
      className="rounded-sm border border-ink bg-surface px-(--auth-field-px) py-(--auth-gap-sm) text-auth-body font-medium text-ink"
    >
      {message}
    </div>
  );
}
