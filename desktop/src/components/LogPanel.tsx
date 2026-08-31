interface LogEntry {
  level: "info" | "warning" | "error";
  message: string;
}

export function LogPanel({ entries, terminalError }: { entries: LogEntry[]; terminalError?: string }) {
  return (
    <section className="log-panel" aria-label="Log técnico">
      {terminalError && <p role="alert">{terminalError}</p>}
      <div role="log" aria-live="polite" aria-label="Atividade técnica" tabIndex={0}>
        {entries.map((entry, index) => <p key={`${entry.level}-${index}`}>[{entry.level}] {entry.message}</p>)}
      </div>
    </section>
  );
}
