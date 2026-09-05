/// Mensagens de recusa do worker chegam pelo canal estruturado de eventos e
/// ja sao redigidas sem caminho da maquina — "Snapshot aprovado possui
/// arquivos extras ou ausentes.", "o scan atual nao contem metadados para
/// arquivos do relatorio: www/data/Map007.json". Sao elas que dizem ao
/// usuario o que corrigir, e as telas as descartavam para mostrar apenas
/// "falhou". O motivo passa a aparecer, mas so quando esta livre de caminho
/// absoluto: nem todo caminho de erro do worker e redigido, e a tela nao
/// pode vazar o disco do usuario.
const ABSOLUTE_PATH = /[a-z]:[\\/]|\\\\|(?:^|\s)\/\S/i;

export function withReason(base: string, reason?: string): string {
  const detail = (reason ?? "").trim();
  if (detail === "" || ABSOLUTE_PATH.test(detail)) return base;
  return `${base} Motivo: ${detail}`;
}
