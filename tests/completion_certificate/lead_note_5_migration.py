"""certk-p1-fu LEAD NOTE 5 (lead rulings a, c and the 11 nodes new at 77fbaf8b): MECHANICAL restatement of the native
evidence to the fixed inspector's protocol. Native evidence is the structured object {full_name, type_expr, axioms};
the native claim digest is SHA-256 of canonical JSON {full_name, type_expr_sha256, axioms}. No verdict, refusal code
or accepted/refused outcome changes. ONE script; MAPPING below is the explicit table (sections: A checker/golden,
B fu_repair1, C review p0r2-p0r4, D review p1r1). Usage: python n8_certk_ln5.py <tree>

Categories: inspector_triple (evidence shape / digest from the inspector triple), nsderive (source and namespace from
the fixture's own spec), golden_remap (ruling c: the regenerated goldens), native_assert (the one ruled-in assertion:
the native golden's three digest components).
"""
import sys
from collections import Counter
from pathlib import Path

CATEGORIES = {"inspector_triple", "nsderive", "golden_remap", "native_assert"}


def apply(tree, edits):
    tree = Path(tree)
    per = Counter()
    for i, e in enumerate(edits):
        assert e["category"] in CATEGORIES, (i, e["category"])
        assert e["old"] != e["new"], (i, e["file"])
        path = tree / e["file"]
        data = path.read_bytes()
        eol = b"\r\n" if b"\r\n" in data else b"\n"
        old = e["old"].encode("utf-8").replace(b"\n", eol)
        new = e["new"].encode("utf-8").replace(b"\n", eol)
        found = data.count(old)
        if found != e["count"]:
            sys.exit(f"edit {i} {e['file']}: expected {e['count']} occurrence(s), found {found}: {e['old'][:80]!r}")
        path.write_bytes(data.replace(old, new))
        per[(e["file"], e["category"])] += e["count"]
    return per


CHK = "tests/completion_certificate/test_checker.py"
GLD = "tests/completion_certificate/test_golden.py"
FU1 = "tests/completion_certificate/test_checker_fu_repair1.py"
P0R2 = "tests/_review_certk_p0r2/test_review.py"
P0R3 = "tests/_review_certk_p0r3/test_review.py"
P0R4 = "tests/_review_certk_p0r4/test_review.py"
P1R1 = "tests/_review_certk_p1r1/test_review.py"

MAPPING = [
    # ---- A: test_checker.py (bounded pair from its own spec; digest from the real inspector's triple) ----
    {"section": "A", "file": CHK, "category": "inspector_triple", "count": 1,
     "old": "from g6.completion_certificate import checker\n",
     "new": "from g6.completion_certificate import checker, generator, trusted  # LEAD NOTE 5 (certk-p1-fu)\n"},
    {"section": "A", "file": CHK, "category": "nsderive", "count": 1,
     "old": 'BYTE_CASES = {"non_canonical_bytes", "non_canonical_bytes_bom"}\n',
     "new": 'BYTE_CASES = {"non_canonical_bytes", "non_canonical_bytes_bom"}\n'
            'NONCE = "0123456789abcdef0123456789abcdef"  # LEAD NOTE 5: the goldens\' generation nonce\n'},
    {"section": "A", "file": CHK, "category": "nsderive", "count": 1,
     "old": """    text = (GOLDEN / "native_decide/Certificate.lean").read_text(encoding="utf-8")
    text = text.replace("theorem ev_n1_model : Ev .proved (Obl.claim .n1_model) := .proof n1_model_proof",
                        "theorem ev_n1_model : Ev .bounded (Obl.claim .n1_model) := "
                        ".weaken (by decide) (.proof n1_model_proof)")
    text = text.replace("=> .discharged .proved ev_n1_model", "=> .discharged .bounded ev_n1_model")
    text = text.replace("theorem native_zero : discount 0 0 = 0", helper)
    text = text.replace("exact Nat.le_of_eq native_zero\\n", use)
    doc = json.loads((GOLDEN / "native_decide/certificate.json").read_bytes())
    doc["known_discharged"][0]["strength"] = "bounded-checked"
""",
     "new": """    # LEAD NOTE 5 (certk-p1-fu): generated from bounded_pair's own spec, whose private namespace differs from the
    # golden's; the golden metadata is rebased to it. Its native claim digest stays the golden's (stale) until a
    # caller derives the fresh inspector triple with with_native_digest.
    spec = bounded_spec(helper, use)
    text = generator.generate(spec, NONCE).decode("utf-8")
    golden = (GOLDEN / "native_decide/certificate.json").read_text(encoding="utf-8")
    doc = json.loads(golden.replace(generator.private_namespace(spec_for("native_decide")),
                                    generator.private_namespace(spec)))
    doc["known_discharged"][0]["strength"] = "bounded-checked"
"""},
    {"section": "A", "file": CHK, "category": "inspector_triple", "count": 1,
     "old": """def with_native_digest(doc: dict, typ: str) -> dict:
    next(a for a in doc["known_unknowns"]["assumptions"] if a["axiom"] == NATIVE)["claim_sha256"] = sha(
        typ.encode("utf-8"))
    return doc
""",
     "new": """def with_native_digest(doc: dict, evidence: dict) -> dict:
    \"\"\"LEAD NOTE 5 (certk-p1-fu): the native claim digest is SHA-256 of canonical JSON of the inspector triple
    {full_name, type_expr_sha256, axioms}, recomputed here from the inspector's evidence.\"\"\"
    triple = {"full_name": evidence["full_name"], "type_expr_sha256": sha(evidence["type_expr"].encode("utf-8")),
              "axioms": evidence["axioms"]}
    next(a for a in doc["known_unknowns"]["assumptions"] if a["axiom"] == evidence["full_name"])["claim_sha256"] = sha(
        canonical(triple))
    return doc
"""},
    {"section": "A", "file": CHK, "category": "inspector_triple", "count": 1,
     "old": """    return " ".join(answer.split(" : ", 1)[1].split())


def test_bounded_native_with_derived_digest_is_accepted(lean, tmp_path):
""",
     "new": """    return " ".join(answer.split(" : ", 1)[1].split())


def inspected_native(lean, text: str, spec: dict, tmp_path) -> dict:
    \"\"\"LEAD NOTE 5 (certk-p1-fu): the fixed inspector's structured evidence for the one native auxiliary of
    ``text``, compiled with real Lean under ``spec``.\"\"\"
    evidence, = trusted.inspect_environment(lean, text, spec, execute=direct(tmp_path))["native_types"].values()
    return evidence


def test_bounded_native_with_derived_digest_is_accepted(lean, tmp_path):
"""},
    {"section": "A", "file": CHK, "category": "nsderive", "count": 1,
     "old": "def printed_type(lean, text: str, tmp_path) -> str:\n",
     "new": "def printed_type(lean, text: str, tmp_path, spec: dict) -> str:\n"},
    {"section": "A", "file": CHK, "category": "nsderive", "count": 1,
     "old": '    probe = text + f"set_option pp.fullNames true in\\n#print _root_.{NATIVE}\\n"\n',
     "new": '    native = f"{generator.private_namespace(spec)}.native_zero._native.native_decide.ax_1_1"  # LEAD NOTE 5\n'
            '    probe = text + f"set_option pp.fullNames true in\\n#print _root_.{native}\\n"\n'},
    {"section": "A", "file": CHK, "category": "nsderive", "count": 1,
     "old": "    collapsed = printed_type(lean, text, tmp_path)\n",
     "new": "    collapsed = printed_type(lean, text, tmp_path, bounded_spec(*variant))  # LEAD NOTE 5: the spec's native\n"},
    {"section": "A", "file": CHK, "category": "inspector_triple", "count": 1,
     "old": """    text, doc = bounded_pair()
    assert check(text, doc, tmp_path, lean, spec=bounded_spec())["verdict"] == "accepted"
""",
     "new": """    text, doc = bounded_pair()
    doc = with_native_digest(doc, inspected_native(lean, text, bounded_spec(), tmp_path))  # LEAD NOTE 5: its triple
    assert check(text, doc, tmp_path, lean, spec=bounded_spec())["verdict"] == "accepted"
"""},
    {"section": "A", "file": CHK, "category": "inspector_triple", "count": 1,
     "old": "with_native_digest(doc, printed_type(lean, changed, tmp_path))",
     "new": "with_native_digest(doc, inspected_native(lean, changed, bounded_spec(*variant), tmp_path))"},
    {"section": "A", "file": CHK, "category": "inspector_triple", "count": 1,
     "old": "    doc = with_native_digest(doc, printed_type(lean, text, tmp_path))\n",
     "new": "    doc = with_native_digest(doc, inspected_native(lean, text, bounded_spec(helper, use), tmp_path))  # LEAD NOTE 5\n"},
    {"section": "A", "file": CHK, "category": "inspector_triple", "count": 1,
     "old": """    assert literal not in collapsed
    refused = check(text, with_native_digest(copy.deepcopy(doc), collapsed), tmp_path, lean,
                    spec=bounded_spec(*variant))
    assert refused["reason_code"] == "G6_E_CERTIFICATE_DIGEST"
    kept = collapsed.replace("alpha β", literal)
""",
     "new": """    assert literal not in collapsed
    # LEAD NOTE 5 (certk-p1-fu): the claim is the inspector triple. The stale control collapses whitespace in the
    # inspector's type Expr text as the printer collapsed it; the kept one is the inspector's own evidence.
    kept = inspected_native(lean, text, bounded_spec(*variant), tmp_path)
    collapsed_evidence = {**kept, "type_expr": " ".join(kept["type_expr"].split())}
    refused = check(text, with_native_digest(copy.deepcopy(doc), collapsed_evidence), tmp_path, lean,
                    spec=bounded_spec(*variant))
    assert refused["reason_code"] == "G6_E_CERTIFICATE_DIGEST"
"""},
    # ---- A: test_golden.py (the oracle's native claim is the inspector triple; printer helper kept as diagnostic) ----
    {"section": "A", "file": GLD, "category": "inspector_triple", "count": 1,
     "old": "import json\nimport re\nimport subprocess\n",
     "new": "import json\nimport os\nimport re\nimport subprocess\n"},
    {"section": "A", "file": GLD, "category": "inspector_triple", "count": 1,
     "old": """    proposition = checker.axiom_type(answers[0], axiom)
    assert proposition, answers
    return proposition
""",
     "new": """    proposition = checker.axiom_type(answers[0], axiom)
    assert proposition, answers
    return proposition


def native_claim(source: str, axiom: str) -> str:
    \"\"\"LEAD NOTE 5 (certk-p1-fu): the native claim the format now pins, as canonical JSON text of
    {full_name, type_expr_sha256, axioms}. The fixed inspector's own evidence function runs on the compiled source
    (no spec, no printer); its SHA-256 is the claim digest.\"\"\"
    program = lean432_program()
    with tempfile.TemporaryDirectory(prefix="certificate-native-claim-") as scratch:
        (Path(scratch) / "Inspect.lean").write_bytes((PACKAGE / "lean/Inspect.lean").read_bytes())
        (Path(scratch) / "Proof.lean").write_bytes(source.encode("utf-8"))
        for module in ("Inspect", "Proof"):
            subprocess.run([program, "-o", f"{module}.olean", f"{module}.lean"], cwd=scratch, capture_output=True,
                           encoding="utf-8", timeout=120, check=True)
        probe = ("import Proof\\nimport Inspect\\nopen Lean Meta in\\nrun_meta do\\n"
                 f"  logInfo (← G6Inspect.nativeEvidence `{axiom}).compress\\n")
        (Path(scratch) / "Probe.lean").write_bytes(probe.encode("utf-8"))
        run = subprocess.run([program, "--json", "Probe.lean"], cwd=scratch, capture_output=True, encoding="utf-8",
                             timeout=120, check=True, env=dict(os.environ, LEAN_PATH=scratch))
    messages, _ = parse_messages(run.stdout)
    answer, = [m["text"] for m in messages if m["severity"] == "information"]
    evidence = json.loads(answer)
    return json.dumps({"full_name": evidence["full_name"], "axioms": evidence["axioms"],
                       "type_expr_sha256": hashlib.sha256(evidence["type_expr"].encode("utf-8")).hexdigest()},
                      sort_keys=True, separators=(",", ":"), ensure_ascii=True)
"""},
    {"section": "A", "file": GLD, "category": "inspector_triple", "count": 1,
     "old": '                expression = native_proposition(source, assumption["axiom"])\n',
     "new": '                expression = native_claim(source, assumption["axiom"])  # LEAD NOTE 5: the inspector triple\n'},
    {"section": "A", "file": GLD, "category": "inspector_triple", "count": 1,
     "old": '    proposition = native_proposition(source, native["axiom"])\n',
     "new": '    proposition = native_claim(source, native["axiom"])  # LEAD NOTE 5: the inspector triple\n'},
    {"section": "A", "file": GLD, "category": "native_assert", "count": 1,
     "old": '    assert native["claim_sha256"] == hashlib.sha256(proposition.encode("utf-8")).hexdigest()\n',
     "new": '    assert native["claim_sha256"] == hashlib.sha256(proposition.encode("utf-8")).hexdigest()\n'
            '    # LEAD NOTE 5 (ruled in): the generated sidecar records the same three digest components.\n'
            '    assert json.loads(proposition) == load("native_decide", "native_propositions.json")[native["axiom"]]\n'},
    # ---- B: test_checker_fu_repair1.py (synthetic replies carry the structured inspector evidence) ----
    {"section": "B", "file": FU1, "category": "inspector_triple", "count": 1,
     "old": 'def synthetic(native=None, typ="True"):\n',
     "new": '''def native_evidence(native, typ="True"):
    """LEAD NOTE 5 (certk-p1-fu): the fixed inspector's structured native evidence {full_name, type_expr, axioms};
    ``typ`` stands in for the type Expr representation in these synthetic replies."""
    return {"full_name": native, "type_expr": typ, "axioms": [native]}


def native_claim(native, typ="True"):
    """LEAD NOTE 5: the format's native claim digest, SHA-256 of canonical JSON {full_name, type_expr_sha256, axioms}."""
    evidence = native_evidence(native, typ)
    return checker._sha(json.dumps({"full_name": evidence["full_name"], "axioms": evidence["axioms"],
                                    "type_expr_sha256": checker._sha(evidence["type_expr"].encode("utf-8"))},
                                   sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8"))


def synthetic(native=None, typ="True"):
'''},
    {"section": "B", "file": FU1, "category": "inspector_triple", "count": 1,
     "old": '"native_types": {native: typ} if native else {}})',
     "new": '"native_types": {native: native_evidence(native, typ)} if native else {}})'},
    {"section": "B", "file": FU1, "category": "inspector_triple", "count": 1,
     "old": """        "claim_sha256": checker._sha(b"True"), "basis": "compiled evaluation", "checker": "Lean 4.32.0",
        "subject": "calibration",
    })
    doc["known_unknowns"]["assumptions"].sort(key=lambda a: a["axiom"])
    result = check(spec, doc, execute=synthetic(native) if enabled else never_start)
""",
     "new": """        "claim_sha256": native_claim(native), "basis": "compiled evaluation", "checker": "Lean 4.32.0",  # LEAD NOTE 5
        "subject": "calibration",
    })
    doc["known_unknowns"]["assumptions"].sort(key=lambda a: a["axiom"])
    result = check(spec, doc, execute=synthetic(native) if enabled else never_start)
"""},
    {"section": "B", "file": FU1, "category": "inspector_triple", "count": 1,
     "old": """    doc["known_unknowns"]["assumptions"][0]["claim_sha256"] = checker._sha(b"True")
    doc["known_discharged"][0]["strength"] = "proved"
    old = generator.private_namespace(spec)
    spec["evidence"][0]["strength"] = "proved"
    doc = json.loads(json.dumps(doc).replace(old, generator.private_namespace(spec)))  # LEAD NOTE 4: rebase
""",
     "new": """    doc["known_discharged"][0]["strength"] = "proved"
    old = generator.private_namespace(spec)
    spec["evidence"][0]["strength"] = "proved"
    doc = json.loads(json.dumps(doc).replace(old, generator.private_namespace(spec)))  # LEAD NOTE 4: rebase
    # LEAD NOTE 5 (certk-p1-fu): the fresh claim digest is the inspector triple of the rebased native name.
    doc["known_unknowns"]["assumptions"][0]["claim_sha256"] = native_claim(native_for(spec))
"""},
    {"section": "B", "file": FU1, "category": "inspector_triple", "count": 1,
     "old": '"claim_sha256": checker._sha(checker.type_text(typ).encode()), "basis": "compiled evaluation",',
     "new": '"claim_sha256": native_claim(native_for(spec), typ), "basis": "compiled evaluation",  # LEAD NOTE 5'},
    # ---- C: _review_certk_p0r2 ----
    {"section": "C", "file": P0R2, "category": "inspector_triple", "count": 1,
     "old": '            assert row["claim_sha256"] == sha(golden.native_proposition(text, row["axiom"]).encode("utf-8"))\n',
     "new": '            # LEAD NOTE 5 (certk-p1-fu): the native claim is now the fixed inspector\'s triple (golden oracle).\n'
            '            assert row["claim_sha256"] == sha(golden.native_claim(text, row["axiom"]).encode("utf-8"))\n'},
    {"section": "C", "file": P0R2, "category": "golden_remap", "count": 1,
     "old": """    for name in ("Certificate.lean", "certificate.json"):
        run = subprocess.run(["git", "show", f"a98fe3c0:tests/completion_certificate/golden/{case}/{name}"],
                             capture_output=True, check=True, cwd=ROOT)
        (folder / name).write_bytes(run.stdout)
""",
     "new": """    # LEAD NOTE 5 (certk-p1-fu, ruling c): the regenerated golden pair, carrying the original (a98fe3c0) golden's
    # replay digest; the guard must still reject it at the replay digest statement.
    run = subprocess.run(["git", "show", f"a98fe3c0:tests/completion_certificate/golden/{case}/certificate.json"],
                         capture_output=True, check=True, cwd=ROOT)
    regenerated = document(case)
    regenerated["second_checker"]["replay_result_digest"] = json.loads(run.stdout)["second_checker"][
        "replay_result_digest"]
    (folder / "Certificate.lean").write_bytes((GOLDEN / case / "Certificate.lean").read_bytes())
    (folder / "certificate.json").write_bytes(canonical(regenerated))
"""},
    # ---- C: _review_certk_p0r3 ----
    {"section": "C", "file": P0R3, "category": "inspector_triple", "count": 1,
     "old": '    (folder / "renderings.json").write_bytes(canonical({\n',
     "new": '    # LEAD NOTE 5 (certk-p1-fu): the format now pins the fixed inspector\'s triple, not a printer rendering; it\n'
            '    # is recorded beside the printer probes as the "inspector" candidate.\n'
            '    out["inspector"] = module_at("review3_native_claim", GOLDEN.parent / "test_golden.py").native_claim(\n'
            '        source("native_decide"), NATIVE)\n'
            '    (folder / "renderings.json").write_bytes(canonical({\n'},
    {"section": "C", "file": P0R3, "category": "inspector_triple", "count": 2,
     "old": 'sha(" ".join(native_printings["full_names"].split()).encode("utf-8"))',
     "new": 'sha(" ".join(native_printings["inspector"].split()).encode("utf-8"))'},
    {"section": "C", "file": P0R3, "category": "inspector_triple", "count": 1,
     "old": '    # LEAD NOTE 2026-12-08 (repair 3, ruling 1): the format pins pp.fullNames true at the root namespace,\n',
     "new": '    # LEAD NOTE 5 (certk-p1-fu): superseded; the digest is of the fixed inspector\'s triple ("inspector").\n'
            '    # LEAD NOTE 2026-12-08 (repair 3, ruling 1): the format pins pp.fullNames true at the root namespace,\n'},
    {"section": "C", "file": P0R3, "category": "inspector_triple", "count": 1,
     "old": '    assert "pp.fullNames" in (ROOT / "docs/design/completion_certificate_format.md")',
     "new": '    # LEAD NOTE 5 (certk-p1-fu): the format pins the inspector\'s component encoding, not pp.fullNames.\n'
            '    assert "type_expr_sha256" in (ROOT / "docs/design/completion_certificate_format.md")'},
    # ---- C: _review_certk_p0r4 (fixtures copy the native golden: its spec, and the inspector triple) ----
    {"section": "C", "file": P0R4, "category": "nsderive", "count": 1,
     "old": "    spec.loader.exec_module(module)\n    return module\n",
     "new": """    spec.loader.exec_module(module)
    return module


def native_golden_spec(oracle):
    \"\"\"LEAD NOTE 5 (certk-p1-fu): these fixtures copy the native golden's source, so every case name maps to the
    native golden's generation spec (its private namespace) in the oracle.\"\"\"
    spec = oracle.spec_for('native_decide')
    return lambda *_: spec
"""},
    {"section": "C", "file": P0R4, "category": "nsderive", "count": 1,
     "old": "    monkeypatch.setattr(oracle, 'GOLDEN', folder.parent)\n    if change == 'subject':\n",
     "new": "    monkeypatch.setattr(oracle, 'GOLDEN', folder.parent)\n"
            "    monkeypatch.setattr(oracle, 'spec_for', native_golden_spec(oracle))  # LEAD NOTE 5\n"
            "    if change == 'subject':\n"},
    {"section": "C", "file": P0R4, "category": "nsderive", "count": 1,
     "old": "    monkeypatch.setattr(oracle, 'GOLDEN', folder.parent)\n"
            "    oracle.test_golden_derived_digests('review2_changed_native')\n",
     "new": "    monkeypatch.setattr(oracle, 'GOLDEN', folder.parent)\n"
            "    monkeypatch.setattr(oracle, 'spec_for', native_golden_spec(oracle))  # LEAD NOTE 5\n"
            "    oracle.test_golden_derived_digests('review2_changed_native')\n"},
    {"section": "C", "file": P0R4, "category": "nsderive", "count": 1,
     "old": "    monkeypatch.setattr(oracle, 'GOLDEN', folder.parent)\n"
            "    with pytest.raises(AssertionError):\n"
            "        oracle.test_golden_derived_digests('review2_stale_native')\n",
     "new": "    monkeypatch.setattr(oracle, 'GOLDEN', folder.parent)\n"
            "    monkeypatch.setattr(oracle, 'spec_for', native_golden_spec(oracle))  # LEAD NOTE 5\n"
            "    with pytest.raises(AssertionError):\n"
            "        oracle.test_golden_derived_digests('review2_stale_native')\n"},
    {"section": "C", "file": P0R4, "category": "inspector_triple", "count": 1,
     "old": "    native['claim_sha256'] = sha(typ.encode('utf-8'))\n"
            "    assert native['claim_sha256'] != document('native_decide')",
     "new": "    native['claim_sha256'] = sha(oracle.native_claim(text, NATIVE).encode('utf-8'))  # LEAD NOTE 5: inspector triple\n"
            "    assert native['claim_sha256'] != document('native_decide')"},
    # ---- D: _review_certk_p1r1 ----
    {"section": "D", "file": P1R1, "category": "inspector_triple", "count": 1,
     "old": "    next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == native)['claim_sha256'] = "
            "checker._sha(typ.encode('utf-8'))\n",
     "new": """    # LEAD NOTE 5 (certk-p1-fu): the native claim digest is the fixed inspector's triple; the printed type above
    # stays a diagnostic only.
    spec = base.base.bounded_spec("theorem native_zero : (Char.ofNat 34 = Char.ofNat 34) \\u2227 discount 0 0 = 0",
                                  'exact Nat.le_of_eq native_zero.2\\n')
    evidence = trusted.inspect_environment(os.environ['CERTK_REVIEW_LEAN'], text, spec,
                                           execute=real_execute)['native_types'][native]
    triple = {'full_name': evidence['full_name'], 'axioms': evidence['axioms'],
              'type_expr_sha256': checker._sha(evidence['type_expr'].encode('utf-8'))}
    next(a for a in doc['known_unknowns']['assumptions'] if a['axiom'] == native)['claim_sha256'] = checker._sha(
        checker._canonical(triple))
"""},
]

if __name__ == "__main__":
    counts = apply(sys.argv[1], MAPPING)
    for (f, c), n in sorted(counts.items()):
        print(f"{n:5d} {c:17s} {f}")
    print(f"mapping {len(MAPPING)} entries, total {sum(counts.values())} replacements")
