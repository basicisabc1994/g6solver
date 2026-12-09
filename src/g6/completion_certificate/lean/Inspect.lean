/- Fixed certificate inspector. The only input language is JSON data, never Lean syntax.
   Imports deliberately leave extensions and module initializers disabled. -/
import Lean

open Lean Meta

namespace G6Inspect

def field (j : Json) (s : String) : Except String Json := j.getObjVal? s
def str (j : Json) (s : String) : Except String String := do (← field j s).getStr?
def arr (j : Json) (s : String) : Except String (Array Json) := do (← field j s).getArr?
def name (s : String) : Name := s.toName
def c (s : String) : Expr := mkConst (name s)
def failure (s : String) : MetaM α := throwError "{s}"
def get (x : Except String α) : MetaM α :=
  match x with | .ok a => pure a | .error s => failure s

def checked (n : Name) (expected : Expr) (kind : String) : MetaM Unit := do
  let some info := (← getEnv).find? n | failure s!"missing declaration {n}"
  unless info.type == expected do failure s!"structural type mismatch: {n}"
  let correct := match info with
    | .thmInfo _ => kind == "theorem"
    | .axiomInfo _ => kind == "axiom"
    | .defnInfo _ => kind == "def"
    | .opaqueInfo _ => kind == "opaque"
    | _ => false
  unless correct do failure s!"declaration kind mismatch: {n}"

-- loadExts=false intentionally does NOT populate aliasExtension.getState.
-- Read the persistent alias entries themselves, without running import hooks
-- or any submitted initializer. These are Lean's names, not a Python list.
def aliases (env : Environment) : Array AliasEntry := Id.run do
  let mut entries := #[]
  for m in env.header.moduleNames do
    if let some idx := env.getModuleIdx? m then
      entries := entries ++ aliasExtension.getModuleEntries env idx
  return entries

def existing (base : Environment) (s : String) : Bool :=
  let n := name s
  let cert := name ("G6.Cert." ++ s)
  base.contains n || base.contains cert || (aliases base).any (fun a => a.1 == n || a.1 == cert)

def sameConstant (a b : ConstantInfo) : Bool :=
  a.type == b.type && a.levelParams == b.levelParams && a.isUnsafe == b.isUnsafe &&
  a.value? (allowOpaque := true) == b.value? (allowOpaque := true) &&
  match a, b with
  | .inductInfo x, .inductInfo y => x.ctors == y.ctors && x.numParams == y.numParams && x.numIndices == y.numIndices
  | .ctorInfo x, .ctorInfo y => x.induct == y.induct && x.cidx == y.cidx && x.numParams == y.numParams
  | .recInfo x, .recInfo y => x.rules == y.rules
  | .axiomInfo _, .axiomInfo _ | .defnInfo _, .defnInfo _ | .thmInfo _, .thmInfo _ |
    .opaqueInfo _, .opaqueInfo _ | .quotInfo _, .quotInfo _ => true
  | _, _ => false

def environmentBoundary (base env : Environment) (req : Json) : MetaM Unit := do
  let ns := name (← get (str req "namespace"))
  for (n, info) in base.constants.toList do
    let some actual := env.find? n | failure s!"environment missing prelude constant {n}"
    unless sameConstant info actual do failure s!"environment changed prelude constant {n}"
  for (n, _) in env.constants.toList do
    unless base.contains n do
      let user := (privateToUserName? n).getD n
      unless ns.isPrefixOf user do failure s!"environment declaration outside private namespace: {n}"
      let suffix := user.replacePrefix ns .anonymous |>.toString
      if existing base suffix then failure s!"environment existing name: {suffix}"
  for j in (← get (arr req "names")) do
    let n ← get j.getStr?
    if existing base n then failure s!"environment existing name: {n}"
  -- Exports can add aliases even when they add no constant. Check each new
  -- module's entries (including re-exports of an already present alias).
  -- Syntax/notation/macro commands likewise persist parser entries.
  for m in env.header.moduleNames do
    unless base.header.moduleNames.contains m do
      let some idx := env.getModuleIdx? m | failure "environment missing module index"
      unless (aliasExtension.getModuleEntries env idx).isEmpty do
        failure s!"environment added aliases/exports: {m}"
      unless (Parser.parserExtension.ext.getModuleEntries env idx).isEmpty do
        failure s!"environment added parser declarations: {m}"

def cleanBoundary (_base env : Environment) (req : Json) : MetaM Unit := do
  -- Clean was compiled in its OWN Lean process. It contains only the fixed
  -- Prelude, structural signatures and expected statements, never world bodies.
  -- Import into a distinct Environment: Proof is never an import of Clean.
  let clean ← importModules #[{module := `Clean}] {} (loadExts := false)
  let ns ← get (str req "namespace")
  let own := fun s => name (ns ++ "." ++ s)
  let some (.defnInfo dispatcher) := env.find? (own "Obl.claim") | failure "missing submitted claim dispatcher"
  unless dispatcher.levelParams.isEmpty do failure "polymorphic claim dispatcher"
  let expected := fun kind i => do
    let n := name s!"G6Expected.{kind}{i}"
    let some info := clean.find? n | failure s!"missing clean expected type: {n}"
    unless info.levelParams.isEmpty do failure s!"unbound clean universe: {n}"
    return info.type
  for (j, i) in (← get (arr req "claims")).zipIdx do
    let n ← get (str j "name")
    let branch := (mkApp dispatcher.value (mkConst (own ("Obl." ++ n)))).headBeta
    -- Take the actual dispatcher's body, then reduce its generated matcher in
    -- the CLEAN environment. Both sides normalize there, where spec functions
    -- have signatures only. No normalization can read a submitted world body.
    let actual ← withEnv clean (whnf branch)
    let typ ← withEnv clean (whnf (← expected "claim" i))
    unless actual == typ do failure s!"clean structural claim mismatch: {n}"
  for (j, i) in (← get (arr req "models")).zipIdx do
    let n := own (← get (str j "name"))
    let some info := env.find? n | failure s!"missing model: {n}"
    unless info.type == (← expected "model" i) do failure s!"clean structural model mismatch: {n}"
  for (j, i) in (← get (arr req "receipts")).zipIdx do
    let n := own (← get (str j "name"))
    let leaf ← get (str j "leaf")
    let typ := mkApp2 (c "G6.Cert.Receipt") (c ("G6.Cert.Leaf." ++ leaf)) (← expected "receipt" i)
    let some info := env.find? n | failure s!"missing receipt: {n}"
    unless info.type == typ do failure s!"clean structural receipt mismatch: {n}"

def nativeAuxiliary (owners : Array String) (s : String) : Bool := owners.any fun owner =>
  let start := owner ++ "._native.native_decide.ax_"
  let suffix := s.drop start.length |>.toString
  start.isPrefixOf s && !suffix.isEmpty &&
    (suffix.splitOn "_").all (fun p => !p.isEmpty && p.toList.all Char.isDigit)

def nativeEvidence (n : Name) : MetaM Json := do
  let some info := (← getEnv).find? n | failure s!"missing native constant {n}"
  let axioms ← collectAxioms n
  -- Repr serializes the actual Expr constructors, names, levels and literals.
  -- Pretty printing is deliberately not an input to the proposition digest.
  return Json.mkObj [("full_name", toJson n.toString), ("type_expr", toJson (reprStr info.type)),
    ("axioms", toJson (axioms.map Name.toString |>.qsort (· < ·)))]

def inspect (req : Json) : MetaM (Json × Json) := do
  let ns ← get (str req "namespace")
  let own := fun s => name (ns ++ "." ++ s)
  let co := fun s => mkConst (own s)
  let obl := co "Obl"
  let claim := co "Obl.claim"
  let claims ← get (arr req "claims")
  let some (.inductInfo obligationInfo) := (← getEnv).find? (own "Obl") | failure "missing Obl inductive"
  let constructors ← claims.toList.mapM fun j => return own ("Obl." ++ (← get (str j "name")))
  unless obligationInfo.ctors == constructors && obligationInfo.numParams == 0 && obligationInfo.numIndices == 0 &&
      obligationInfo.type == mkSort Level.one && obligationInfo.levelParams.isEmpty && !obligationInfo.isUnsafe do
    failure "structural inventory type mismatch"
  for ctor in constructors do
    let some info := (← getEnv).find? ctor | failure s!"missing obligation constructor {ctor}"
    unless info.type == obl do failure s!"structural constructor type mismatch: {ctor}"
  let some claimInfo := (← getEnv).find? (own "Obl.claim") | failure "missing claim dispatcher"
  unless claimInfo.type == (← mkArrow obl (mkSort Level.zero)) do failure "structural claim dispatcher type mismatch"
  let mut checkedNames : Array Name := #[]
  for j in (← get (arr req "predicates")) do
    let n ← get (str j "name")
    let mut t := mkSort Level.zero
    let args ← get (arr j "args")
    for arg in args.reverse do
      let a ← get arg.getStr?
      let typ := if a == "Prop" then mkSort Level.zero else c a
      t ← mkArrow typ t
    checked (own n) t "opaque"
    checkedNames := checkedNames.push (own n)
  for j in (← get (arr req "receipts")) do
    let n ← get (str j "name")
    let some info := (← getEnv).find? (own n) | failure s!"missing receipt {n}"
    checked (own n) info.type "axiom"
    checkedNames := checkedNames.push (own n)
  for j in (← get (arr req "models")) do
    let n ← get (str j "name")
    let some info := (← getEnv).find? (own n) | failure s!"missing model {n}"
    checked (own n) info.type "theorem"
    checkedNames := checkedNames.push (own n)
  let mut reported : Array Name := #[]
  for j in (← get (arr req "evidence")) do
    let n ← get (str j "name")
    let strength ← get (str j "strength")
    let t := mkApp2 (c "G6.Cert.Ev") (c ("G6.Cert.Strength." ++ strength))
      (mkApp claim (co ("Obl." ++ n)))
    checked (own ("ev_" ++ n)) t "theorem"
    reported := reported.push (own ("ev_" ++ n))
  let status := mkApp (c "G6.Cert.Status") (mkApp claim (mkBVar 0))
  checked (own "certificate") (mkForall (name "o") .default obl status) "def"
  let tier ← get ((← get (field req "tier")).getNat?)
  let lhs := mkApp2 (co "ok") (mkNatLit tier) (mkBVar 0)
  let eq := mkApp3 (mkConst ``Eq [Level.one]) (c "Bool") lhs (c "Bool.true")
  checked (own s!"tier{tier}_ok") (mkForall (name "o") .default obl eq) "theorem"
  reported := reported ++ #[own "certificate", own s!"tier{tier}_ok"]
  checkedNames := checkedNames ++ reported
  let receipts ← (← get (arr req "receipts")).mapM fun j => return own (← get (str j "name"))
  let native ← get ((← get (field req "native")).getBool?)
  let owners ← (← get (arr req "native_owners")).mapM fun j => return (← get j.getStr?)
  let mut deps := #[]
  let mut nativeTypes := #[]
  for n in checkedNames do
    let axioms ← collectAxioms n
    for ax in axioms do
      let s := ax.toString
      let auxiliary := nativeAuxiliary owners s
      let nativeAx := s == "Lean.ofReduceBool" || s == "Lean.trustCompiler" || auxiliary
      unless #["propext", "Classical.choice", "Quot.sound"].contains s || receipts.contains ax || (native && nativeAx) do
        failure s!"AXIOM: {n} depends on {ax}"
      if nativeAx then
        if !nativeTypes.any (fun p => p.1 == s) then
          nativeTypes := nativeTypes.push (s, ← nativeEvidence ax)
    if reported.contains n then
      deps := deps.push (n.toString, toJson (axioms.map Name.toString |>.qsort (· < ·)))
  return (Json.mkObj deps.toList, Json.mkObj nativeTypes.toList)

def reply (code detail : String) (deps nativeTypes : Json := Json.mkObj []) : Json :=
  Json.mkObj [("schema", toJson "g6.inspect/1"), ("version", toJson Lean.versionString),
    ("reason_code", toJson code), ("detail", toJson detail), ("axioms", deps), ("native_types", nativeTypes)]

def main (args : List String) : IO UInt32 := do
  let out ← IO.getStdout
  try
    unless args.length == 1 do throw (IO.userError "expected one JSON request")
    let req ← IO.ofExcept (Json.parse args[0]!)
    initSearchPath (← findSysroot) ["."]
    -- No loadExts, plugins, initializer execution, parser, elaborator or user code.
    let base ← importModules #[{module := `G6Prelude}] {} (loadExts := false)
    let env ← importModules #[{module := `Proof}] {} (loadExts := false)
    let checks : MetaM Unit := do
      environmentBoundary base env req
      cleanBoundary base env req
    let (_, _) ← (checks.run' {}).toIO
      {fileName := "<g6-inspector>", fileMap := default} {env := env}
    let ((deps, types), _) ← ((inspect req).run' {}).toIO
      {fileName := "<g6-inspector>", fileMap := default} {env := env}
    out.putStrLn ((reply "" "" deps types).compress)
  catch e =>
    let detail := e.toString
    let code := if (detail.splitOn "AXIOM:").length > 1 then
      (if (detail.splitOn "sorryAx").length > 1 then "G6_E_LEAN_SORRY" else "G6_E_LEAN_NONSTANDARD_AXIOM")
      else "G6_E_CERTIFICATE_LAYOUT"
    out.putStrLn ((reply code detail).compress)
  return 0

end G6Inspect

def main := G6Inspect.main
