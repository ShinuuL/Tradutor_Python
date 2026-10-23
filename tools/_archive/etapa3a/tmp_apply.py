def cmd_apply(
    translated_dir,
    game_root,
    approve,
    return_result=False,
    approved_snapshot_manifest=None,
    approved_snapshot_hash=None,
    artifact_callback=None,
):
    """Copia traduzidos sobre o jogo com backup .bak e manifesto.

    Sem aprovacao: nenhuma escrita, exit 3.

    Idempotente: se o arquivo ja possui ``.bak`` e o conteudo atual do jogo
    continua identico a um estado nosso (o ``sha256_after`` da ultima aplicacao,
    ou o ``sha256_before`` registrado no manifesto quando nada foi aplicado
    ainda; na falta de registro, o hash do proprio ``.bak``), o apply REAPLICA
    a copia traduzida MANTENDO o ``.bak`` original byte-identico (nao regenera
    backup nem duplica entrada no manifesto). Isso permite refazer rodadas de
    traducao seguidas sem remover backup. Se o arquivo do jogo mudou para fora
    dos dois estados acima (modificacao externa), aquele arquivo e ABORTADO com
    nota clara e nada e escrito nele.

    Codigos de saida: 0 ok | 2 entrada invalida ou falha de gravacao |
    3 sem aprovacao | 4 nada aplicado (arquivo(s) protegido(s)).
    """
    if not approve:
        print("ERRO: escrita nos arquivos do jogo exige --i-approve-write-game-files.")
        print("Nada foi gravado.")
        return _legacy_or_result(
            CommandResult(
                3, {}, [], "A aprovacao para escrita no jogo e obrigatoria."
            ),
            return_result,
        )

    translated_dir = Path(translated_dir)
    game_root = Path(game_root)
    if not translated_dir.is_dir():
        print("ERRO: pasta traduzida nao encontrada: %s" % translated_dir)
        return _legacy_or_result(
            CommandResult(2, {}, [], "Pasta traduzida nao encontrada."),
            return_result,
        )
    if not game_root.is_dir():
        print("ERRO: raiz do jogo nao encontrada: %s" % game_root)
        return _legacy_or_result(
            CommandResult(2, {}, [], "Raiz do jogo nao encontrada."), return_result
        )

    if bool(approved_snapshot_manifest) != bool(approved_snapshot_hash):
        print("ERRO: manifesto e hash do snapshot aprovado devem ser informados juntos.")
        print("Nada foi gravado.")
        return _legacy_or_result(
            CommandResult(2, {}, [], "Snapshot aprovado incompleto."), return_result
        )

    if approved_snapshot_manifest:
        try:
            candidates = _approved_snapshot_candidates(
                translated_dir,
                approved_snapshot_manifest,
                approved_snapshot_hash,
            )
        except CliError as exc:
            print("ERRO: %s" % exc)
            print("Nada foi gravado.")
            return _legacy_or_result(
                CommandResult(exc.exit_code, {}, [], str(exc)), return_result
            )
    else:
        candidates = []
        for path in sorted(translated_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(translated_dir).as_posix()
            parts = rel.split("/")
            # Relatorios e manifesto sao descartados por NOME em qualquer
            # profundidade, como o backend Rust faz. Comparar pelo caminho
            # exato so pegaria a raiz da pasta de saida, e um relatorio
            # aninhado viraria "payload" do jogo.
            if path.name in NON_GAME_FILES or rel.endswith(".tmp"):
                continue
            # Pastas de trabalho do pipeline (chunks, prompts, controles dos
            # workers) moram ao lado da copia traduzida e nunca devem entrar
            # no jogo. Sem isto o apply copiava os .jsonl de chunk para dentro
            # da arvore do jogo.
            if any(part in NON_GAME_DIRS for part in parts[:-1]):
                continue
            candidates.append((rel, path, None))

    manifest_path = translated_dir / MANIFEST_NAME
    old_doc = load_manifest(manifest_path)
    old_total = 0
    old_entries = []
    migrated = False
    if old_doc is not None:
        manifest_root = str(old_doc.get("game_root") or "")
        if manifest_root and not _same_path(manifest_root, game_root):
            print(
                "ERRO: manifesto pertence a outra raiz de jogo: %s"
                % manifest_root
            )
            print("Nada foi gravado.")
            return _legacy_or_result(
                CommandResult(2, {}, [], "Manifesto pertence a outra raiz de jogo."),
                return_result,
            )
        # Migrador leve: manifesto antigo com entradas relativas/absolutas
        # duplicadas e normalizado+dedupado na carga; ``created`` e o bloco
        # ``restored`` permanecem intactos (o regravamento acontece junto da
        # escrita unica do manifesto, antes de qualquer escrita no jogo).
        old_total = len(old_doc.get("entries") or [])
        old_entries, migrated = normalize_manifest_entries(old_doc)
        if migrated:
            print(
                "Nota: manifesto anterior regravado normalizado/deduplicado"
                " (%d -> %d entradas)." % (old_total, len(old_entries))
            )
    registered_by_file = {}
    for entry in old_entries:
        registered_by_file[str(entry.get("file"))] = entry

    plan = []       # tudo que sera escrito (backup novo ou reaproveitado)
    protected = []  # (rel, motivo): jogo mudou desde o backup; nao escrever
    missing = []
    for rel, source_path, approved_bytes in candidates:
        original = _safe_game_path(game_root, rel)
        if original is None or not original.is_file():
            missing.append(rel)
            continue
        bak = Path(str(original) + ".bak")
        if not bak.exists():
            plan.append(
                {
                    "file": rel,
                    "bak": _canonical_path(bak),
                    "sha256_before": sha256_of(original),
                    "ts": time.time(),
                    "_orig": original,
                    "_src": source_path,
                    "_approved_bytes": approved_bytes,
                    "_keep_bak": False,
                    "_registered": False,
                }
            )
            continue
        # .bak ja existe: reaplicar so se o jogo ainda estiver em um estado
        # que NOSEHAMOS o direito de sobrescrever. Ha dois estados validos:
        # ``sha256_before`` (ainda nao aplicamos nada) e ``sha256_after`` da
        # ultima aplicacao nossa (ja aplicamos e podemos refazer). Qualquer
        # outro conteudo significa que o jogo mudou por fora e aborta.
        current_hash = sha256_of(original)
        registered = registered_by_file.get(rel)
        trusted_hash = None
        last_applied = None
        if registered is not None and _same_path(registered.get("bak"), str(bak)):
            # Comparacao canonica: manifesto antigo pode ter gravado o .bak
            # em forma relativa ou absoluta; o arquivo fisico e o mesmo.
            trusted_hash = str(registered.get("sha256_before") or "") or None
            last_applied = str(registered.get("sha256_after") or "") or None
        reference_hash = trusted_hash
        if reference_hash is None:
            # .bak orfao (manifesto ausente/perdido): o proprio .bak define
            # o estado original conhecido.
            try:
                reference_hash = sha256_of(bak)
            except OSError:
                reference_hash = None
        already_applied = last_applied is not None and current_hash == last_applied
        if reference_hash is None or (
            current_hash != reference_hash and not already_applied
        ):
            protected.append(
                (
                    rel,
                    "jogo mudou desde o backup; .bak preservado",
                )
            )
            continue
        plan.append(
            {
                "file": rel,
                "bak": _canonical_path(bak),
                "sha256_before": reference_hash,
                "ts": (
                    float(registered.get("ts"))
                    if trusted_hash is not None and registered.get("ts")
                    else time.time()
                ),
                "_orig": original,
                "_src": source_path,
                "_approved_bytes": approved_bytes,
                "_keep_bak": True,
                # Entrada ja registrada no manifesto nao pode duplicar;
                # orfaos ganham registro novo com o hash do proprio .bak.
                "_registered": trusted_hash is not None,
            }
        )

    doc = old_doc or {"created": _now_iso(), "entries": []}
    doc["game_root"] = _canonical_path(game_root)
    doc["entries"] = _merge_manifest_entries(old_entries, plan)
    # Manifesto gravado ANTES da primeira escrita no jogo.
    _atomic_write_text(
        manifest_path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    )
    recovery_artifacts = [("appliedManifest", manifest_path)]
    if artifact_callback is not None:
        artifact_callback("appliedManifest", manifest_path)

    written = 0
    reused = 0
    failures = []
    for entry in plan:
        original = entry["_orig"]
        bak = Path(entry["bak"])
        if entry["_keep_bak"]:
            # Reaplicacao idempotente: o .bak original permanece intocado;
            # apenas confirma que segue legivel antes de sobrescrever o jogo.
            reused += 1
            try:
                bak.read_bytes()
            except OSError as exc:
                failures.append((entry["file"], _ascii(exc)))
                continue
        else:
            data = original.read_bytes()
            try:
                bak.write_bytes(data)
                if bak.read_bytes() != data:
                    raise OSError("backup divergente apos gravar")
            except OSError as exc:
                failures.append((entry["file"], _ascii(exc)))
                continue
        try:
            source_bytes = entry["_approved_bytes"]
            if source_bytes is None:
                source_bytes = entry["_src"].read_bytes()
            original.write_bytes(source_bytes)
        except OSError as exc:
            failures.append((entry["file"], _ascii(exc)))
            continue
        written += 1
        # Estado que NOS gravamos: e o que autoriza a reaplicar por cima.
        entry["_sha256_after"] = hashlib.sha256(source_bytes).hexdigest()

    if any(entry.get("_sha256_after") for entry in plan):
        doc["entries"] = _merge_manifest_entries(old_entries, plan, finalize=True)
        _atomic_write_text(
            manifest_path, json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
        )

    print(
        "Aplicados: %d | backup reaproveitado: %d | protegidos (jogo mudou): %d"
        " | sem original: %d"
        % (written, reused, len(protected), len(missing))
    )
    for entry in plan:
        if entry["_keep_bak"]:
            print("  reaplicado, backup original mantido: %s" % entry["file"])
    for rel, motivo in protected:
        print("  abortado, %s: %s" % (motivo, rel))
    for rel in missing:
        print("  ignorado, original ausente no jogo: %s" % rel)
    for rel, detail in failures:
        print("  falha ao gravar: %s (%s)" % (rel, detail))

    counts = {
        "applied": written,
        "reusedBackups": reused,
        "protected": len(protected),
        "missingOriginal": len(missing),
        "failures": len(failures),
    }
    if failures:
        return _legacy_or_result(
            CommandResult(
                2,
                counts,
                recovery_artifacts,
                "Falha ao aplicar um ou mais arquivos.",
            ),
            return_result,
        )
    if written == 0 and protected:
        return _legacy_or_result(
            CommandResult(
                4,
                counts,
                recovery_artifacts,
                "Nenhum arquivo foi aplicado por protecao do jogo.",
            ),
            return_result,
        )
    return _legacy_or_result(
        CommandResult(0, counts, recovery_artifacts), return_result
    )


