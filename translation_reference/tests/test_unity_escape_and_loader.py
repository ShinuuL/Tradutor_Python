# -*- coding: utf-8 -*-
"""Vetores dourados do leitor/escritor do formato XUnity.AutoTranslator.

Cobre o port fiel de `TextHelper.ReadTranslationLineAndDecode`
(`bbepis/XUnity.AutoTranslator`, branch master,
`src/XUnity.AutoTranslator.Plugin.Core/Utilities/TextHelper.cs`), que vive em
`verify_unity_translations.py`, e o contrato entre esse leitor e o escritor
`escape_xunity` (`merge_unity_translations.py`).

Por que este arquivo existe
---------------------------
O port do leitor e o guardiao do formato de `manual_translations.txt`, mas e
codigo novo e sua fidelidade ao C# estava afirmada so na docstring. Se alguem
mexer no guard `if lidx > 1` sem saber o que e, o gate passa a aprovar tudo
silenciosamente -- exatamente o modo de falha que o gate existe para impedir.
Estes vetores sao a ancora no comportamento real do C#.

Os vetores sao conferidos contra o C# de maos, nao contra o port: quando o
port divergisse, quem se corrige e o port, nunca o vetor.

Armadilha ja encontrada: o `if (lidx > 1) return null;` do C# NAO e o guarda
que descarta uma linha com dois `=`. Como `lines[lidx++]` e pos-incremento, ao
chegar no segundo `=` o `lidx` ainda vale 1, o guarda nao dispara, e a linha
morre depois no `if (lidx != 1) return null;` do fim do laco. O resultado
observavel e o mesmo (a linha e descartada), por isso o port e fiel; mas quem
ler a docstring de `escape_xunity` e for corrigir o `lidx > 1` achando que ele e
o responsavel pelo bug do `<size=130%>` vai mexer no lugar errado.

Somente biblioteca padrao. Mensagens em pt-BR sem acento.
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS_DIR = HERE.parent / "scripts"
LIB_DIR = SCRIPTS_DIR / "lib"
for extra in (str(SCRIPTS_DIR), str(LIB_DIR)):
    if extra not in sys.path:
        sys.path.insert(0, extra)

from verify_unity_translations import read_translation_line_and_decode  # noqa: E402
from merge_unity_translations import escape_xunity  # noqa: E402


# ---------------------------------------------------------------------------
# Fixtures: as strings reais dos ids 100 e 101 de
# reports/unity_assets/sensei_cando_aniything/todo.json, copiadas sem
# alteracao. O `\n` delas e a sequencia de DOIS caracteres (backslash + n) que
# o inventario carrega; o leitor converte para LF de verdade na decodificacao.
# ---------------------------------------------------------------------------

JP100 = "\\n\\n\u3042\u3063\u2026\u3093\u2026<size=130%>\u2665</size>"
EN100 = "\\n\\nAa... nn...<size=130%>\u2665</size>"

JP101 = "\\n\\n\u306f\u3041\u3063\u2026\u306f\u3041\u3063\u2026<size=130%>\u2665</size>"
EN101 = "\\n\\nHaah... haah...<size=130%>\u2665</size>"

# O mesmo par do id 100, porem escrito como aparece no ARQUIVO: '\n' com UMA
# barra so, que o leitor converte em LF de verdade. E diferente do que
# `escape_xunity` produz, porque no inventario o '\n' e literal e o escritor
# dobra a barra. Os dois caminhos precisam estar ancorados.
BUG_KEY_ESCAPED = (
    "\\n\\n\u3042\u3063\u2026\u3093\u2026<size\\=130%>\u2665</size>"
)
BUG_VALUE_ESCAPED = (
    "\\n\\nAa... nn...<size\\=130%>\u2665</size>"
)
BUG_LINE_ESCAPED = BUG_KEY_ESCAPED + "=" + BUG_VALUE_ESCAPED

# O contralado: o MESMO par com o '=' do rich text cru.
BUG_KEY_RAW = "\\n\\n\u3042\u3063\u2026\u3093\u2026<size=130%>\u2665</size>"
BUG_VALUE_RAW = "\\n\\nAa... nn...<size=130%>\u2665</size>"
BUG_LINE_RAW = BUG_KEY_RAW + "=" + BUG_VALUE_RAW


def decode(line):
    """Chama o port e normaliza o resultado para comparacao.

    Devolve `(valor, excecao)`: exatamente um dos dois e `None`. Normalizar
    aqui mantem cada assercao do arquivo testes curta e deixa a mensagem de
    falha falar do valor recebido.
    """
    try:
        return read_translation_line_and_decode(line), None
    except Exception as exc:  # noqa: BLE001 - o teste precisa inspecionar
        return None, exc


# ---------------------------------------------------------------------------
# Testes: vetores dourados do leitor
# ---------------------------------------------------------------------------

class ReadTranslationLineAndDecodeGoldenTests(unittest.TestCase):
    """Vetores dourados extraidos e conferidos contra o C# real."""

    # (rotulo, entrada, esperado)
    GOLDEN = (
        ("segundo '=' descarta a linha", "a=b=c", None),
        ("linha sem '=' e descartada", "abc", None),
        ("string vazia e descartada", "", None),
        ("'\\=' vira '=' dentro da chave", r"a\=b=v", ["a=b", "v"]),
        ("'\\\\' vira uma barra so", r"a\\b=v", ["a\\b", "v"]),
        ("'\\n' vira LF de verdade", r"a\nb=v", ["a\nb", "v"]),
        ("'\\r' vira CR de verdade", r"a\rb=v", ["a\rb", "v"]),
        ("'\\u0041' vira 'A'", r"a\u0041b=v", ["aAb", "v"]),
        ("escape desconhecido preserva a barra", r"a\qb=v", ["a\\qb", "v"]),
        ("'//' antes do '=' descarta a linha", "a//b=v", None),
        ("'%3D' legado vira '='", "a%3Db=v", ["a=b", "v"]),
        ("barra solitaria no fim, sem '='", "a\\", None),
        ("chave vazia e valida", "=v", ["", "v"]),
        ("escape do '=' em rich text TMP", r"a\=<size\=130%>x=B",
         ["a=<size=130%>x", "B"]),
    )

    def test_golden_vectors(self):
        for rotulo, linha, esperado in self.GOLDEN:
            with self.subTest(rotulo=rotulo, entrada=linha):
                recebido, erro = decode(linha)
                self.assertIsNone(
                    erro,
                    msg=f"entrada {linha!r}: o C# nao lanca aqui, mas o port "
                        f"lancou {type(erro).__name__}: {erro}",
                )
                self.assertEqual(
                    recebido,
                    esperado,
                    msg=f"entrada {linha!r}: esperava {esperado!r}, "
                        f"recebeu {recebido!r}",
                )

    def test_equals_guard_is_pinned_by_the_empty_key_vector(self):
        """O vetor `'=v'` e o que tem dentes contra o guard `lidx > 1`.

        Se alguem afrouxar `if lidx > 1` para `if lidx > 0` (ou remove-lo), uma
        chave vazia passa a ser tratada como segundo `=` e a linha e
        descartada: `'=v'` deixaria de devolver `['', 'v']`. Os demais vetores
        continuam dando `None` nessa hipotese, entao este e o unico que
        denuncia a troca.
        """
        recebido, erro = decode("=v")
        self.assertIsNone(erro, msg=f"port lancou {type(erro).__name__}: {erro}")
        self.assertEqual(
            recebido,
            ["", "v"],
            msg=f"esperava ['', 'v'] (chave vazia aceita); recebeu {recebido!r}",
        )

    def test_end_of_line_lidx_check_drops_the_second_equals_line(self):
        """A segunda '=' morre no `lidx != 1` do fim, e nao no guarda `lidx > 1`.

        Fixa o comportamento que a docstring de `escape_xunity` atribui ao
        guarda errado: com `a=b=c` o resultado e `None` em qualquer caso, mas
        o caminho que produz o `None` e o `lidx != 1` do fim do laco.
        """
        recebido, erro = decode("a=b=c")
        self.assertIsNone(erro, msg=f"port lancou {type(erro).__name__}: {erro}")
        self.assertEqual(
            recebido,
            None,
            msg=f"esperava None (linha com dois '=' e descartada); "
                f"recebeu {recebido!r}",
        )


class ReadTranslationLineAndDecodeMalformedUnicodeTests(unittest.TestCase):
    """`\\u` malformado: o C# lanca `Exception`, o port lanca `ValueError`."""

    MALFORMED = (
        # (rotulo, entrada) - o C# lanca FormatException (subclasse de
        # Exception) ou Exception, conforme o caso.
        ("faltam digitos hex", r"k=\u12"),
        ("digitos nao sao hex", r"k=\u00zz"),
    )

    def test_malformed_unicode_raises(self):
        for rotulo, linha in self.MALFORMED:
            with self.subTest(rotulo=rotulo, entrada=linha):
                try:
                    recebido = read_translation_line_and_decode(linha)
                except ValueError as exc:
                    continue
                self.fail(
                    f"entrada {linha!r}: esperava ValueError (o C# lanca "
                    f"Exception), mas devolveu {recebido!r} sem erro"
                )

    def test_malformed_unicode_message_points_at_the_line(self):
        """O erro nao pode ser generico: precisa dizer o que leu."""
        with self.assertRaises(ValueError) as ctx:
            read_translation_line_and_decode(r"k=\u00zz")
        msg = str(ctx.exception)
        self.assertIn(
            "00zz",
            msg,
            msg=f"esperava que a mensagem citasse os 4 digitos lidos ('00zz'); "
                f"recebeu {msg!r}",
        )

    def test_wellformed_unicode_does_not_raise(self):
        """Prova que o raise acima e especifico do formato, nao do port."""
        for entrada, esperado in (
            (r"k=\u0041", ["k", "A"]),
            (r"k=\u3042\u3044", ["k", "\u3042\u3044"]),
            ("k=abc", ["k", "abc"]),
        ):
            with self.subTest(entrada=entrada):
                recebido, erro = decode(entrada)
                self.assertIsNone(
                    erro,
                    msg=f"entrada {entrada!r}: esperava sucesso, mas o port "
                        f"lancou {type(erro).__name__}: {erro}",
                )
                self.assertEqual(
                    recebido,
                    esperado,
                    msg=f"entrada {entrada!r}: esperava {esperado!r}, "
                        f"recebeu {recebido!r}",
                )


# ---------------------------------------------------------------------------
# Testes: contrato entre o escritor e o leitor
# ---------------------------------------------------------------------------

class EscapeThenReadRoundTripTests(unittest.TestCase):
    """`escape_xunity` seguido do leitor devolve o texto original.

    Este e o teste que amarra o escritor (`merge_unity_translations.escape_xunity`,
    que monta o arquivo) ao leitor (`verify_unity_translations.read_translation_line_and_decode`,
    que faz o gate). O arquivo real tem 528 registros e cada registro e
    `escape_xunity(chave) + "=" + escape_xunity(valor)`, entao e essa a forma
    exercitada aqui. Nao se testa o arquivo gerado: isso e trabalho do
    verificador, nao deste arquivo.
    """

    # (rotulo, chave, valor)
    ROUND_TRIP_OK = (
        ("barra seguido de '='", "a\\=b", "x"),
        ("'=' no meio do texto", "x\\=y", "y"),
        ("barra imediatamente antes de '='", "\\=z", "z"),
        ("LF real", "a\nb", "v"),
        ("CR real", "a\rb", "v"),
        ("'%' que nao forma %3D", "a%b", "v"),
        ("texto vazio como valor", "k", ""),
    )

    def test_round_trip_preserves_tricky_text(self):
        for rotulo, chave, valor in self.ROUND_TRIP_OK:
            with self.subTest(rotulo=rotulo, chave=chave, valor=valor):
                linha = escape_xunity(chave) + "=" + escape_xunity(valor)
                recebido, erro = decode(linha)
                self.assertIsNone(
                    erro,
                    msg=f"linha {linha!r}: o C# nao lanca aqui, mas o port "
                        f"lancou {type(erro).__name__}: {erro}",
                )
                self.assertEqual(
                    recebido,
                    [chave, valor],
                    msg=f"linha {linha!r} (de chave {chave!r} e valor "
                        f"{valor!r}): esperava o par [{chave!r}, {valor!r}], "
                        f"recebeu {recebido!r}",
                )

    def test_bare_line_is_not_a_record(self):
        """Uma linha so com texto escapado, sem `=`, nao vira registro.

        Explica o limite do round-trip acima: `escape_xunity("")` devolve `""`,
        e o leitor rejeita linha vazia (`string.IsNullOrEmpty` no C# e
        `lidx != 1` no fim do port). O vazio so e valido como VALOR de um
        registro, que e o caso testado em `ROUND_TRIP_OK`.
        """
        self.assertEqual(escape_xunity(""), "", msg="escape_xunity('') deveria devolver ''")
        recebido, erro = decode(escape_xunity(""))
        self.assertIsNone(erro, msg=f"port lancou {type(erro).__name__}: {erro}")
        self.assertEqual(
            recebido,
            None,
            msg=f"esperava None (linha sem '=' nao e registro); "
                f"recebeu {recebido!r}",
        )


class KnownRoundTripGapTests(unittest.TestCase):
    """Lacunas reais de round-trip, encontradas e reportadas ao dev.

    Nao sao vetores dourados do port: sao defeitos do escritor `escape_xunity`
    (ou do proprio formato do plugin), que ficam aqui com dentes em vez de
    silenciados. Nenhum vetor foi "ajustado para passar".
    """

    @unittest.expectedFailure
    def test_double_slash_survives_the_round_trip(self):
        """DEFLAZADO (reportado ao dev, nao corrigido aqui).

        `TextHelper.EscapeNewlines` do C# escapa `//` como `\\/\\/`. O
        `escape_xunity` Python NAO escapa `/`. Entao um texto com `//` chega
        cru ao leitor, que trata `//` como inicio de comentario inline,
        descarta a linha e a traducao SOME em silencio -- o mesmo modo de
        falha silencioso que o escape do `=` existe para impedir.

        Nao ha `//` em nenhum dos 528 registros de
        `sensei_cando_aniything` (chaves e valores: 0 ocorrencias), entao o
        arquivo gerado hoje esta inteiro. A lacuna e latente, nao ativa.

        Corrigir `escape_xunity` mudaria `manual_translations.txt` gerado e
        esta fora do escopo desta etapa, entao o teste fica como
        expectedFailure: se alguem escapar a `/`, este vira "unexpected
        success" e o unittest acusa, forcando a revisao.
        """
        linha = escape_xunity("a//b") + "=" + escape_xunity("v")
        recebido, erro = decode(linha)
        self.assertIsNone(
            erro,
            msg=f"linha {linha!r}: esperava sucesso, mas o port lancou "
                f"{type(erro).__name__}: {erro}",
        )
        self.assertEqual(
            recebido,
            ["a//b", "v"],
            msg=f"linha {linha!r}: esperava ['a//b', 'v'], "
                f"recebeu {recebido!r}. O leitor trata '//' como comentario "
                f"inline e descarta a linha; o escape de '//' do "
                f"EscapeNewlines do C# esta faltando em escape_xunity.",
        )

    def test_percent_3d_is_lossy_by_design_of_the_plugin_format(self):
        """`%3D` no texto NAO sobrevive, e isso e limitacao do plugin.

        O leitor trata `%3D` como `=` incondicionalmente (compatibilidade com
        o encoding antigo de newline) e o `EscapeNewlines` do C# tambem nao
        escapa `%`. Logo nao existe, no formato do plugin, como representar um
        `%3D` literal: e uma ambiguidade upstream, nao um bug do port nem do
        `escape_xunity`. Por isso este teste AFIRMA o comportamento real em vez
        de esperar o impossivel.

        Atencao ao montar o caso: o texto `'a%3Db'` nao contem nenhum `=`
        (sao os 4 caracteres `%`, `3`, `D`, `b`), entao `escape_xunity` nao tem
        o que escapar e devolve o texto intacto. O que corrompe o dado e o
        leitor, que come o `%3D` como `=` e entrega `a=b` onde estava
        `a%3Db`.

        Nao ha `%3D` nos 528 registros de `sensei_cando_aniything`.
        """
        linha = escape_xunity("a%3Db") + "=" + escape_xunity("v")
        self.assertEqual(
            linha,
            "a%3Db=v",
            msg=f"esperava a linha 'a%3Db=v' (o texto nao tem '=' para "
                f"escapar), recebeu {linha!r}",
        )
        recebido, erro = decode(linha)
        self.assertIsNone(
            erro,
            msg=f"linha {linha!r}: esperava sucesso, mas o port lancou "
                f"{type(erro).__name__}: {erro}",
        )
        self.assertEqual(
            recebido,
            ["a=b", "v"],
            msg=f"linha {linha!r}: esperava ['a=b', 'v'] (o '%3D' do texto vira "
                f"'=' e o dado se perde), recebeu {recebido!r}",
        )


# ---------------------------------------------------------------------------
# Testes: os vetores do defeito silencioso
# ---------------------------------------------------------------------------

class EqualsBugVectorTests(unittest.TestCase):
    """Os dois vetores do bug da etapa 1, lado a lado.

    O vetor com `\\=` carrega o registro; o vetor sem `\\=` perde a linha
    inteira. Os dois estao aqui porque o segundo so tem valor como prova do
    primeiro: e ele que mostra que o escape esta fazendo alguma coisa.
    """

    def test_escaped_eq_line_is_loaded_with_its_full_key(self):
        esperado = ["\n\n\u3042\u3063\u2026\u3093\u2026<size=130%>\u2665</size>",
                    "\n\nAa... nn...<size=130%>\u2665</size>"]
        recebido, erro = decode(BUG_LINE_ESCAPED)
        self.assertIsNone(
            erro,
            msg=f"linha {BUG_LINE_ESCAPED!r}: o leitor nao deveria lancar, "
                f"mas lancou {type(erro).__name__}: {erro}",
        )
        self.assertIsNotNone(
            recebido,
            msg=f"linha {BUG_LINE_ESCAPED!r}: esperava o par completo, "
                f"recebeu {recebido!r} (None = linha descartada)",
        )
        self.assertEqual(
            recebido,
            esperado,
            msg=f"linha {BUG_LINE_ESCAPED!r}: esperava {esperado!r} "
                f"(o '\\n' vira LF e o '\\=' vira '='), recebeu {recebido!r}",
        )

    def test_unescaped_eq_line_is_dropped(self):
        recebido, erro = decode(BUG_LINE_RAW)
        self.assertIsNone(
            erro,
            msg=f"linha {BUG_LINE_RAW!r}: o leitor nao deveria lancar, mas "
                f"lancou {type(erro).__name__}: {erro}",
        )
        self.assertEqual(
            recebido,
            None,
            msg=f"linha {BUG_LINE_RAW!r} (com o '=' do rich text sem "
                f"escapar): esperava None, porque o leitor descarta a linha "
                f"inteira ao encontrar um segundo '='; recebeu {recebido!r}",
        )

    def test_escaping_the_eq_is_exactly_what_flips_the_outcome(self):
        """O par de vetores, comparado lado a lado.

        Deixa o defeito e a correcao na mesma tela: a unica diferenca entre as
        duas linhas e o `\\=` no rich text, e ela muda o resultado de `None`
        para o par completo.
        """
        com_escape = decode(BUG_LINE_ESCAPED)[0]
        sem_escape = decode(BUG_LINE_RAW)[0]
        self.assertIsNone(
            sem_escape,
            msg=f"sem escape, esperava None; recebeu {sem_escape!r} "
                f"(linha {BUG_LINE_RAW!r})",
        )
        self.assertEqual(
            com_escape,
            ["\n\n\u3042\u3063\u2026\u3093\u2026<size=130%>\u2665</size>",
             "\n\nAa... nn...<size=130%>\u2665</size>"],
            msg=f"com escape, esperava o par completo; "
                f"recebi {com_escape!r} (linha {BUG_LINE_ESCAPED!r})",
        )


# ---------------------------------------------------------------------------
# Testes: regressao do escape do '=' (o defeito silencioso)
# ---------------------------------------------------------------------------

class EqualsEscapeRegressionTests(unittest.TestCase):
    """Regressao do defeito silencioso: um `=` de rich text perdia o registro.

    Este arquivo de teste existe por causa do que aconteceu na etapa 1. O rich
    text do TextMeshPro usa `=` (`<size=130%>`) e o leitor do XUnity descarta
    a linha INTEIRA quando encontra um segundo `=` nao escapado. Os ids 100 e
    101 do inventario de `sensei_cando_aniything` carregam esse markup dos dois
    lados, entao as duas traducoes sumiam em silencio: o jogo rodava, o gate
    tambem, e o arquivo inteiro nao carregava.

    Nao ha sintaxe que isso possa gerar: nao ha aviso, nao ha log. Por isso o
    teste abaixo e a unica defesa -- ele falha alto se o escape do `=` sumir de
    `escape_xunity`.
    """

    def test_id_100_line_survives_the_loader_with_the_eq_escape(self):
        # Monta a linha exatamente como `merge_unity_translations` grava.
        linha = escape_xunity(JP100) + "=" + escape_xunity(EN100)

        # Pre-condicao: o escape do '=' tem que estar na linha. Se alguem
        # remover o `.replace("=", "\\=")` final de `escape_xunity`, o
        # rich text volta a ficar cru e esta assercao falha antes do resto --
        # com mensagem dizendo exatamente o que sumiu.
        self.assertIn(
            r"<size\=130%>",
            linha,
            msg=f"a linha {linha!r} nao tem '<size\\=130%>' escapado: o escape "
                f"final do '=' de escape_xunity foi removido ou alterado. "
                f"Esperava o '\\=' que impede o leitor de descartar a linha.",
        )

        recebido, erro = decode(linha)
        self.assertIsNone(
            erro,
            msg=f"linha {linha!r}: o leitor nao deveria lancar, mas lancou "
                f"{type(erro).__name__}: {erro}",
        )
        self.assertIsNotNone(
            recebido,
            msg=f"linha {linha!r}: esperava um par [chave, valor], recebeu "
                f"{recebido!r} (None = registro descartado: e o defeito "
                f"silencioso que o escape do '=' evita).",
        )
        self.assertEqual(
            recebido,
            [JP100, EN100],
            msg=f"linha {linha!r}: esperava o par [{JP100!r}, {EN100!r}] "
                f"(round trip exato, com o '\\n' literal do inventario "
                f"preservado), recebeu {recebido!r}",
        )

    def test_id_101_line_survives_the_loader_with_the_eq_escape(self):
        linha = escape_xunity(JP101) + "=" + escape_xunity(EN101)
        self.assertIn(
            r"<size\=130%>",
            linha,
            msg=f"a linha {linha!r} nao tem '<size\\=130%>' escapado: o escape "
                f"final do '=' de escape_xunity foi removido ou alterado.",
        )
        recebido, erro = decode(linha)
        self.assertIsNone(
            erro,
            msg=f"linha {linha!r}: o leitor nao deveria lancar, mas lancou "
                f"{type(erro).__name__}: {erro}",
        )
        self.assertIsNotNone(
            recebido,
            msg=f"linha {linha!r}: esperava um par [chave, valor], recebeu "
                f"{recebido!r} (None = registro descartado).",
        )
        self.assertEqual(
            recebido,
            [JP101, EN101],
            msg=f"linha {linha!r}: esperava o par [{JP101!r}, {EN101!r}] "
                f"(round trip exato), recebeu {recebido!r}",
        )

    def test_unescaped_eq_version_is_dropped(self):
        """O contralado: SEM o `\\=`, a mesma linha morre. E o defeito.

        Este e o teste que prova que a protecao do teste anterior nao e
        decorativa. Ele roda o texto pelo mesmo leitor sem passar por
        `escape_xunity` e exige `None`; se o leitor deixar de descartar a
        linha, o defeito original esta de volta e este teste acusa.
        """
        linha_crua = JP100 + "=" + EN100
        recebido, erro = decode(linha_crua)
        self.assertIsNone(
            erro,
            msg=f"linha {linha_crua!r}: o leitor nao deveria lancar, mas "
                f"lancou {type(erro).__name__}: {erro}",
        )
        self.assertEqual(
            recebido,
            None,
            msg=f"linha {linha_crua!r} (com '=' de rich text sem escapar): "
                f"esperava None (o leitor descarta a linha inteira ao ver o "
                f"segundo '='), recebeu {recebido!r}",
        )

    def test_both_ids_escape_their_internal_equals(self):
        """Os dois ids realos, lado a lado, com e sem escape.

        Deixa explicito no arquivo qual par de registros some: 100 e 101.
        """
        for jp, en in ((JP100, EN100), (JP101, EN101)):
            with self.subTest(jp=jp):
                com_escape = escape_xunity(jp) + "=" + escape_xunity(en)
                sem_escape = jp + "=" + en
                self.assertIsNotNone(
                    decode(com_escape)[0],
                    msg=f"com escape, esperava par; "
                        f"recebi {decode(com_escape)[0]!r} de {com_escape!r}",
                )
                self.assertIsNone(
                    decode(sem_escape)[0],
                    msg=f"sem escape, esperava None (registro descartado); "
                        f"recebi {decode(sem_escape)[0]!r} de {sem_escape!r}",
                )


if __name__ == "__main__":
    unittest.main()
