import { render, screen } from "@testing-library/react";
import App from "./App";

test("renders the four-stage application landmark", () => {
  render(<App />);

  expect(screen.getByRole("link", { name: "Pular para o conteúdo principal" })).toHaveAttribute("href", "#main-content");
  expect(screen.getByRole("banner")).toHaveTextContent("TradutorDGames");
  expect(screen.getByRole("main")).toBeInTheDocument();
  expect(screen.getByRole("navigation", { name: "Etapas do fluxo" })).toBeInTheDocument();
  expect(screen.getAllByRole("button").slice(0, 4).map((button) => button.textContent)).toEqual([
    expect.stringContaining("Preparar"),
    expect.stringContaining("Traduzir"),
    expect.stringContaining("Revisar"),
    expect.stringContaining("Aplicar"),
  ]);
  expect(screen.getByRole("button", { current: "step" })).toHaveTextContent("Preparar");
  expect(screen.getByRole("status")).toHaveTextContent("não modifica arquivos do jogo");
});

test("renders the prepare stage as the initial workflow content", () => {
  render(<App />);

  expect(screen.getByRole("heading", { name: "Preparar" })).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("não modifica arquivos do jogo");
});
