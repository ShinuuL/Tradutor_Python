interface JobProgressProps {
  completed: number;
  total?: number;
}

export function JobProgress({ completed, total }: JobProgressProps) {
  if (total === undefined) {
    return <p>{completed} itens processados; total ainda desconhecido</p>;
  }

  return (
    <div>
      <progress value={completed} max={total}>{completed} de {total}</progress>
      <p>{completed} de {total} itens processados</p>
    </div>
  );
}
