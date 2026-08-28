const stages = ["Preparar", "Traduzir", "Revisar", "Aplicar"];

export default function App() {
  return (
    <main aria-label="TradutorDGames">
      <header>
        <p>TradutorDGames</p>
        <h1>Tradução segura de jogos</h1>
      </header>
      <nav aria-label="Etapas do fluxo">
        {stages.map((stage, index) => <section key={stage} aria-current={index === 0 ? "step" : undefined}>
          <h2>{stage}</h2>
        </section>)}
      </nav>
    </main>
  );
}
