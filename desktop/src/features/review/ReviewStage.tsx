import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
  type KeyboardEvent as ReactKeyboardEvent,
  type ColumnFiltersState,
  type PaginationState,
  type RowSelectionState,
  type SortingState,
  type Updater,
} from "@tanstack/react-table";
import { useEffect, useMemo, useRef, useState } from "react";
import type {
  ArtifactPreview,
  JobEvent,
  ReviewCounts,
  ReviewPage,
  ReviewRow,
  ReviewSort,
} from "../../domain/contracts";
import { loadReview, previewArtifact, startSelectedRetry } from "../../ipc/client";
import { useWorkflow } from "../../state/workflow";

const EMPTY_COUNTS: ReviewCounts = {
  tmHit: 0,
  llm: 0,
  pending: 0,
  needsReview: 0,
  failed: 0,
  skip: 0,
};

const EMPTY_PAGE: ReviewPage = {
  rows: [],
  counts: EMPTY_COUNTS,
  total: 0,
  page: 0,
  pageSize: 25,
  totalPages: 0,
};

const statusLabels: Record<string, string> = {
  tm_hit: "Memória",
  llm: "Motor local",
  pending: "Pendente",
  needs_review: "Revisar",
  failed: "Falha",
  skip: "Ignorado",
};

const countItems: Array<{ key: keyof ReviewCounts; label: string; tone: string }> = [
  { key: "tmHit", label: "Memória", tone: "success" },
  { key: "llm", label: "Motor local", tone: "success" },
  { key: "pending", label: "Pendentes", tone: "attention" },
  { key: "needsReview", label: "Revisar", tone: "attention" },
  { key: "failed", label: "Falhas", tone: "error" },
  { key: "skip", label: "Ignorados", tone: "muted" },
];

function eligibleForRetry(row: ReviewRow): boolean {
  return row.status === "failed" || row.status === "needs_review";
}

function resolveUpdater<T>(updater: Updater<T>, previous: T): T {
  return typeof updater === "function"
    ? (updater as (value: T) => T)(previous)
    : updater;
}

function sortLabel(label: string, state: false | "asc" | "desc"): string {
  if (state === "asc") return `Ordenar por ${label.toLocaleLowerCase("pt-BR")}, crescente`;
  if (state === "desc") return `Ordenar por ${label.toLocaleLowerCase("pt-BR")}, decrescente`;
  return `Ordenar por ${label.toLocaleLowerCase("pt-BR")}`;
}

function activateOnKeyboard(event: ReactKeyboardEvent<HTMLElement>, action: () => void) {
  if (event.key !== "Enter" && event.key !== " ") return;
  event.preventDefault();
  action();
}

interface RetryRun {
  jobId?: string;
  selection: RowSelectionState;
}

function SortableHeader({
  label,
  sorted,
  onClick,
}: {
  label: string;
  sorted: false | "asc" | "desc";
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      className="review-sort"
      aria-label={sortLabel(label, sorted)}
      onClick={onClick}
    >
      <span aria-hidden="true">{label} {sorted === "asc" ? "↑" : sorted === "desc" ? "↓" : "↕"}</span>
    </button>
  );
}

export function ReviewStage() {
  const { state, dispatch } = useWorkflow();
  const managedProjectId = state.review?.projectId;
  const managedReportArtifactId = state.review?.reportArtifactId;
  const [reviewPage, setReviewPage] = useState<ReviewPage>(EMPTY_PAGE);
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize: 25 });
  const [sorting, setSorting] = useState<SortingState>([{ id: "itemId", desc: false }]);
  const [columnFilters, setColumnFilters] = useState<ColumnFiltersState>([]);
  const [rowSelection, setRowSelection] = useState<RowSelectionState>({});
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string>();
  const [retrying, setRetrying] = useState(false);
  const [retryError, setRetryError] = useState<string>();
  const [preview, setPreview] = useState<ArtifactPreview>();
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string>();
  const [refreshVersion, setRefreshVersion] = useState(0);
  const retryButtonRef = useRef<HTMLButtonElement>(null);
  const previewButtonRef = useRef<HTMLButtonElement>(null);
  const previewHeadingRef = useRef<HTMLHeadingElement>(null);
  const retryRunRef = useRef<RetryRun | undefined>(undefined);

  const columns = useMemo<ColumnDef<ReviewRow>[]>(() => [
    {
      id: "selection",
      header: "Selecionar",
      enableSorting: false,
      cell: ({ row }) => (
        <label className="review-checkbox-target">
          <input
            type="checkbox"
            aria-label={`Selecionar item ${row.original.itemId}`}
            checked={row.getIsSelected()}
            disabled={!row.getCanSelect()}
            onChange={row.getToggleSelectedHandler()}
          />
        </label>
      ),
    },
    {
      accessorKey: "status",
      header: ({ column }) => (
        <SortableHeader
          label="Status"
          sorted={column.getIsSorted()}
          onClick={() => column.toggleSorting(column.getIsSorted() === "asc")}
        />
      ),
      cell: ({ row }) => (
        <span className={`review-status review-status--${row.original.status}`}>
          {statusLabels[row.original.status] ?? row.original.status}
        </span>
      ),
    },
    {
      accessorKey: "file",
      header: ({ column }) => (
        <SortableHeader
          label="Arquivo"
          sorted={column.getIsSorted()}
          onClick={() => column.toggleSorting(column.getIsSorted() === "asc")}
        />
      ),
      cell: ({ getValue }) => <code>{String(getValue())}</code>,
    },
    {
      accessorKey: "line",
      header: ({ column }) => (
        <SortableHeader
          label="Linha"
          sorted={column.getIsSorted()}
          onClick={() => column.toggleSorting(column.getIsSorted() === "asc")}
        />
      ),
      cell: ({ row }) => <span aria-label={`Linha ${row.original.line}`}>{row.original.line}</span>,
    },
    { accessorKey: "source", header: "Origem", enableSorting: false },
    {
      accessorKey: "translated",
      header: "Tradução",
      enableSorting: false,
      cell: ({ getValue }) => String(getValue()) || <span className="review-empty">Sem tradução</span>,
    },
    {
      accessorKey: "notes",
      header: "Notas",
      enableSorting: false,
      cell: ({ getValue }) => String(getValue()) || <span className="review-empty">Sem notas</span>,
    },
  ], []);

  const table = useReactTable({
    data: reviewPage.rows,
    columns,
    getCoreRowModel: getCoreRowModel(),
    getRowId: (row) => row.itemId,
    enableRowSelection: (row) => !retrying && eligibleForRetry(row.original),
    manualFiltering: true,
    manualSorting: true,
    manualPagination: true,
    rowCount: reviewPage.total,
    pageCount: reviewPage.totalPages,
    state: { pagination, sorting, columnFilters, rowSelection },
    onRowSelectionChange: setRowSelection,
    onSortingChange: (updater) => {
      setSorting((previous) => resolveUpdater(updater, previous).slice(0, 1));
      setPagination((previous) => ({ ...previous, pageIndex: 0 }));
      setRowSelection({});
    },
    onColumnFiltersChange: (updater) => {
      setColumnFilters((previous) => resolveUpdater(updater, previous));
      setPagination((previous) => ({ ...previous, pageIndex: 0 }));
      setRowSelection({});
    },
    onPaginationChange: (updater) => {
      setPagination((previous) => resolveUpdater(updater, previous));
      setRowSelection({});
    },
  });

  const statusFilter = String(columnFilters.find((filter) => filter.id === "status")?.value ?? "");
  const activeSort = sorting[0];
  const reportArtifactId = managedReportArtifactId;

  useEffect(() => {
    if (!managedProjectId) return;
    let active = true;
    const sortBy = (activeSort?.id ?? "itemId") as ReviewSort;
    setLoading(true);
    setLoadError(undefined);
    void loadReview({
      projectId: managedProjectId,
      ...(statusFilter ? { status: statusFilter } : {}),
      sortBy,
      sortDirection: activeSort?.desc ? "descending" : "ascending",
      page: pagination.pageIndex,
      pageSize: pagination.pageSize,
    })
      .then((page) => {
        if (!active) return;
        setReviewPage(page);
        setRowSelection((previous) => Object.fromEntries(
          page.rows
            .filter((row) => previous[row.itemId] && eligibleForRetry(row))
            .map((row) => [row.itemId, true]),
        ));
        if (page.reportArtifactId) {
          dispatch({
            type: "reviewLoaded",
            projectId: managedProjectId,
            reportArtifactId: page.reportArtifactId,
          });
        }
      })
      .catch(() => {
        if (active) setLoadError("Não foi possível carregar a revisão. Tente atualizar a lista.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [activeSort?.desc, activeSort?.id, dispatch, managedProjectId, pagination.pageIndex, pagination.pageSize, refreshVersion, statusFilter]);

  useEffect(() => {
    if (preview) previewHeadingRef.current?.focus();
  }, [preview]);

  useEffect(() => {
    if (retryError && !retrying) retryButtonRef.current?.focus();
  }, [retryError, retrying]);

  const restoreRetrySelection = (jobId: string, message: string) => {
    const retryRun = retryRunRef.current;
    if (!retryRun || (retryRun.jobId && retryRun.jobId !== jobId)) return false;
    setRowSelection(retryRun.selection);
    retryRunRef.current = undefined;
    setRetryError(message);
    setRetrying(false);
    return true;
  };

  const finishRetrySuccessfully = (jobId: string) => {
    const retryRun = retryRunRef.current;
    if (!retryRun || (retryRun.jobId && retryRun.jobId !== jobId)) return false;
    retryRunRef.current = undefined;
    setRetrying(false);
    setRefreshVersion((previous) => previous + 1);
    return true;
  };

  const onJobEvent = (event: JobEvent) => {
    if (event.event === "started") dispatch({ type: "jobStarted", jobId: event.jobId, operation: event.operation });
    if (event.event === "progress") dispatch({ type: "jobProgressed", jobId: event.jobId, completed: event.completed, total: event.total });
    if (event.event === "log") dispatch({ type: "jobEventLogged", jobId: event.jobId, level: event.level, message: event.message });
    if (event.event === "error") {
      dispatch({ type: "jobFailed", jobId: event.jobId, message: "A repetição falhou.", recoverable: true });
      restoreRetrySelection(event.jobId, "A repetição falhou. Revise a seleção e tente novamente.");
    }
    if (event.event === "finished") {
      dispatch({ type: "jobFinished", jobId: event.jobId, outcome: event.outcome });
      if (event.outcome === "succeeded" || event.outcome === "needs_review") {
        finishRetrySuccessfully(event.jobId);
      } else if (event.outcome === "cancelled") {
        restoreRetrySelection(event.jobId, "A repetição foi cancelada. Revise a seleção e tente novamente.");
      } else {
        restoreRetrySelection(event.jobId, "A repetição falhou. Revise a seleção e tente novamente.");
      }
    }
  };

  const selectedItemIds = reviewPage.rows
    .filter((row) => rowSelection[row.itemId] && eligibleForRetry(row))
    .map((row) => row.itemId);

  const retrySelection = async () => {
    if (!managedProjectId || !reportArtifactId || selectedItemIds.length === 0) return;
    const selection = { ...rowSelection };
    retryRunRef.current = { selection };
    setRetrying(true);
    setRetryError(undefined);
    try {
      const jobId = await startSelectedRetry({
        projectId: managedProjectId,
        reportArtifactId,
        itemIds: selectedItemIds,
      }, onJobEvent);
      if (retryRunRef.current) retryRunRef.current.jobId = jobId;
      dispatch({ type: "jobStarted", jobId, operation: "retry" });
    } catch {
      const retryRun = retryRunRef.current;
      if (retryRun) setRowSelection(retryRun.selection);
      retryRunRef.current = undefined;
      setRetryError("A repetição não pôde ser iniciada. Revise a seleção e tente novamente.");
      setRetrying(false);
    }
  };

  const showPreview = async () => {
    if (!reportArtifactId) return;
    setPreviewLoading(true);
    setPreviewError(undefined);
    try {
      setPreview(await previewArtifact(reportArtifactId));
    } catch {
      setPreviewError("Não foi possível exibir a prévia. Atualize a lista e tente novamente.");
    } finally {
      setPreviewLoading(false);
    }
  };

  const closePreview = () => {
    setPreview(undefined);
    requestAnimationFrame(() => previewButtonRef.current?.focus());
  };

  if (!managedProjectId) {
    return (
      <section aria-labelledby="review-stage-title">
        <h2 id="review-stage-title">Revisar</h2>
        <p role="status">Nenhum relatório gerenciado está disponível para revisão.</p>
      </section>
    );
  }

  return (
    <section className="review-stage" aria-labelledby="review-stage-title">
      <header className="review-heading">
        <div>
          <p className="eyebrow">Relatório gerenciado</p>
          <h2 id="review-stage-title">Revisar</h2>
          <p>Filtre o lote, confira o texto e repita somente os itens que exigem atenção.</p>
        </div>
        <button
          ref={previewButtonRef}
          type="button"
          onClick={showPreview}
          onKeyDown={(event) => activateOnKeyboard(event, () => {
            void showPreview();
          })}
          disabled={!reportArtifactId || previewLoading}
        >
          {previewLoading ? "Carregando prévia…" : "Pré-visualizar relatório"}
        </button>
      </header>

      <ul className="review-counts" aria-label="Contadores da revisão">
        {countItems.map(({ key, label, tone }) => (
          <li className={`review-count review-count--${tone}`} key={key}>
            <span>{label}</span>
            <strong>{reviewPage.counts[key]}</strong>
          </li>
        ))}
      </ul>

      <div className="review-toolbar" aria-label="Controles da revisão">
        <label>
          Filtrar por status
          <select
            value={statusFilter}
            onChange={(event) => table.getColumn("status")?.setFilterValue(event.target.value || undefined)}
          >
            <option value="">Todos os status</option>
            <option value="tm_hit">Memória</option>
            <option value="llm">Motor local</option>
            <option value="pending">Pendentes</option>
            <option value="needs_review">Revisar</option>
            <option value="failed">Falhas</option>
            <option value="skip">Ignorados</option>
          </select>
        </label>
        <button type="button" onClick={() => table.resetSorting()}>
          Limpar ordenação
        </button>
        <button
          ref={retryButtonRef}
          type="button"
          onClick={retrySelection}
          disabled={selectedItemIds.length === 0 || retrying}
        >
          {retrying
            ? "Iniciando repetição…"
            : `Repetir ${selectedItemIds.length} ${selectedItemIds.length === 1 ? "item selecionado" : "itens selecionados"}`}
        </button>
      </div>

      {loadError && <p role="alert">{loadError}</p>}
      {retryError && <p role="alert">{retryError}</p>}
      {previewError && <p role="alert">{previewError}</p>}
      {loading && <p role="status">Atualizando itens da revisão…</p>}

      <div className="review-table-scroll" tabIndex={0} aria-label="Tabela rolável de revisão">
        <table aria-label="Itens para revisão">
          <thead>
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id}>
                {headerGroup.headers.map((header) => (
                  <th
                    key={header.id}
                    scope="col"
                    aria-label={{ status: "Status", file: "Arquivo", line: "Linha" }[header.column.id]}
                    aria-sort={header.column.getCanSort()
                      ? header.column.getIsSorted() === "asc"
                        ? "ascending"
                        : header.column.getIsSorted() === "desc"
                          ? "descending"
                          : "none"
                      : undefined}
                  >
                    {header.isPlaceholder
                      ? null
                      : flexRender(header.column.columnDef.header, header.getContext())}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id}>
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id}>
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {!loading && reviewPage.rows.length === 0 && <p className="review-empty-state">Nenhum item corresponde ao filtro.</p>}
      </div>

      <nav className="review-pagination" aria-label="Páginas da revisão">
        <button
          type="button"
          aria-label="Página anterior"
          onClick={() => table.previousPage()}
          disabled={!table.getCanPreviousPage() || loading}
        >
          Anterior
        </button>
        <p aria-live="polite">
          Página {pagination.pageIndex + 1} de {Math.max(reviewPage.totalPages, 1)} · {reviewPage.total} itens
        </p>
        <label>
          Itens por página
          <select
            value={pagination.pageSize}
            onChange={(event) => table.setPageSize(Number(event.target.value))}
          >
            {[10, 25, 50].map((pageSize) => <option key={pageSize} value={pageSize}>{pageSize}</option>)}
          </select>
        </label>
        <button
          type="button"
          aria-label="Próxima página"
          onClick={() => table.nextPage()}
          disabled={!table.getCanNextPage() || loading}
        >
          Próxima
        </button>
      </nav>

      {preview && (
        <aside className="artifact-preview" aria-labelledby="artifact-preview-title">
          <div className="artifact-preview-heading">
            <h3 id="artifact-preview-title" ref={previewHeadingRef} tabIndex={-1}>Prévia do relatório</h3>
            <button
              type="button"
              onClick={closePreview}
              onKeyDown={(event) => activateOnKeyboard(event, closePreview)}
            >
              Fechar prévia
            </button>
          </div>
          {preview.truncated && <p role="status" aria-label="Limite da prévia">Prévia limitada ao trecho autorizado.</p>}
          <pre>{preview.content}</pre>
        </aside>
      )}
    </section>
  );
}
