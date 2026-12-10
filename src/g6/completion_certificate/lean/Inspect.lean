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
-- Exceptions carry named data internally; only main emits the bounded detail.
def safeName (s : String) : String :=
  if s.toList.all (fun c => c.isAlphanum || c == '_' || c == '.' || c == '\'') then s else "boundary"

def failureAt (n : Name) (s : String) : MetaM α :=
  let user := (privateToUserName? n).getD n
  let short := (user.toString.splitOn ".").getLast!
  throwError "{(Json.mkObj [("identifier", toJson (safeName short)), ("message", toJson s)]).compress}"

def failure (s : String) : MetaM α := failureAt `boundary s
def get (x : Except String α) : MetaM α :=
  match x with | .ok a => pure a | .error s => failure s

def checked (n : Name) (expected : Expr) (kind : String) : MetaM Unit := do
  let some info := (← getEnv).find? n | failureAt n "missing declaration"
  unless info.type == expected do failureAt n "structural type mismatch"
  let correct := match info with
    | .thmInfo _ => kind == "theorem"
    | .axiomInfo _ => kind == "axiom"
    | .defnInfo _ => kind == "def"
    | .opaqueInfo _ => kind == "opaque"
    | _ => false
  unless correct do failureAt n "declaration kind mismatch"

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

-- Include lazily realized names recorded by imported modules, not just the
-- eagerly materialized constant map. These are Lean environment records.
def inventory (env : Environment) : MetaM (Std.HashMap Name ConstantInfo) := do
  let mut result : Std.HashMap Name ConstantInfo := ∅
  for (n, info) in env.constants.toList do
    result := result.insert n info
  for data in env.header.moduleData do
    for n in data.constNames do
      let some info := env.find? n (skipRealize := true) | failureAt n "environment missing recorded constant"
      result := result.insert n info
    -- extraConstNames also records compiler-only closures, which have no
    -- kernel ConstantInfo. Include every extra that IS a declaration.
    for n in data.extraConstNames do
      if let some info := env.find? n (skipRealize := true) then
        result := result.insert n info
    for info in data.constants do
      let some actual := env.find? info.name (skipRealize := true) |
        failureAt info.name "environment missing recorded constant"
      result := result.insert info.name actual
  return result

def environmentBoundary (base env : Environment) (req : Json) : MetaM Unit := do
  let ns := name (← get (str req "namespace"))
  -- loadExts=false leaves attribute states empty, just like alias state.
  -- Read Lean's persistent module entries, including entries targeting existing
  -- Prelude names. Never execute an import hook or a submitted initializer.
  for m in env.header.moduleNames do
    unless base.header.moduleNames.contains m do
      let some idx := env.getModuleIdx? m | failure "environment missing module index"
      for (n, _) in Compiler.implementedByAttr.ext.getModuleEntries env idx do
        failureAt n "environment added compiler replacement attribute: implemented_by"
      for (n, _) in externAttr.ext.getModuleEntries env idx do
        failureAt n "environment added compiler replacement attribute: extern"
      for (n, _) in regularInitAttr.ext.getModuleEntries env idx do
        failureAt n "environment added compiler replacement attribute: init"
      for (n, _) in builtinInitAttr.ext.getModuleEntries env idx do
        failureAt n "environment added compiler replacement attribute: builtin_init"
      for (n, _) in exportAttr.ext.getModuleEntries env idx do
        failureAt n "environment added compiler replacement attribute: export"
      for e in Compiler.CSimp.ext.ext.getModuleEntries env idx do
        let entry := match e with
          | .global entry => entry
          | .scoped _ entry => entry
        failureAt entry.fromDeclName "environment added compiler replacement attribute: csimp"
  let baseline ← inventory base
  let submitted ← inventory env
  for (n, info) in baseline.toList do
    let some actual := env.find? n | failureAt n "environment missing prelude constant"
    unless sameConstant info actual do failureAt n "environment changed prelude constant"
  for (n, _) in submitted.toList do
    unless baseline.contains n do
      let user := (privateToUserName? n).getD n
      unless ns.isPrefixOf user do failureAt n "environment declaration outside private namespace"
      let suffix := user.replacePrefix ns .anonymous |>.toString
      if existing base suffix then failureAt (name suffix) "environment existing name"
  for j in (← get (arr req "names")) do
    let n ← get j.getStr?
    if existing base n then failureAt (name n) "environment existing name"
  -- Exports can add aliases even when they add no constant. Check each new
  -- module's entries (including re-exports of an already present alias).
  -- Syntax/notation/macro commands likewise persist parser entries.
  for m in env.header.moduleNames do
    unless base.header.moduleNames.contains m do
      let some idx := env.getModuleIdx? m | failure "environment missing module index"
      unless (aliasExtension.getModuleEntries env idx).isEmpty do
        failureAt m "environment added aliases/exports"
      unless (Parser.parserExtension.ext.getModuleEntries env idx).isEmpty do
        failureAt m "environment added parser declarations"

def kernelReplay (base env : Environment) : MetaM Unit := do
  let baseline ← inventory base
  let submitted ← inventory env
  let added := submitted.filter (fun n _ => !baseline.contains n)
  -- Lean's replay reconstructs inductive/mutual groups in dependency order and
  -- calls the kernel's addDecl with fresh options. Imported proofs are data.
  let replayed ← try Environment.replay added base catch _ => failure "environment kernel replay failed"
  let mut kernel := replayed.toKernelEnv
  -- The standard replay deliberately skips unsafe and partial definitions.
  -- Re-add those too; safe proofs have already been checked WITHOUT them.
  for (n, info) in added.toList do
    if (kernel.find? n).isNone then
      let decl ← match info with
        | .defnInfo value => do
          let group ← value.all.mapM fun (member : Name) => do
            let entry? : Option ConstantInfo := added[member]?
            let some (.defnInfo entry) := entry? |
              failureAt member "environment kernel replay missing definition group"
            return entry
          pure (Declaration.mutualDefnDecl group)
        | .opaqueInfo value => pure (Declaration.opaqueDecl value)
        | _ => failureAt n "environment kernel replay omitted constant"
      match kernel.addDecl {} decl with
      | .ok next => kernel := next
      | .error _ => failureAt n "environment kernel replay failed"
  for (n, info) in added.toList do
    let some actual := kernel.find? n | failureAt n "environment kernel replay missing constant"
    unless sameConstant info actual do failureAt n "environment kernel replay changed constant"

-- Before reducing submitted syntax in Clean, bind every referenced name to
-- Clean's declaration. Signature axioms intentionally abstract world bodies;
-- executable generated definitions (including matchers) must be identical.
partial def cleanReferences (env clean : Environment) (owner : Name) (expr : Expr)
    (seen : NameSet := {}) : MetaM NameSet := do
  let mut seen := seen
  for n in expr.getUsedConstants do
    unless seen.contains n do
      seen := seen.insert n
      let some expected := clean.find? n | failureAt owner "clean referenced constant missing"
      let some actual := env.find? n | failureAt owner "clean submitted constant missing"
      unless actual.type == expected.type && actual.levelParams == expected.levelParams do
        failureAt n "clean referenced constant type mismatch"
      seen ← cleanReferences env clean owner actual.type seen
      match expected with
      | .axiomInfo _ => pure ()
      | _ =>
        unless sameConstant actual expected do failureAt n "clean referenced constant mismatch"
        if let some body := actual.value? (allowOpaque := true) then
          seen ← cleanReferences env clean owner body seen
  return seen

def cleanBoundary (_base env : Environment) (req : Json) : MetaM Unit := do
  -- Clean was compiled in its OWN Lean process. It contains only the fixed
  -- Prelude, structural signatures and expected statements, never world bodies.
  -- Import into a distinct Environment: Proof is never an import of Clean.
  let clean ← importModules #[{module := `Clean}] {} (loadExts := false)
  let ns ← get (str req "namespace")
  let own := fun s => name (ns ++ "." ++ s)
  let some (.defnInfo dispatcher) := env.find? (own "Obl.claim") |
    failureAt (own "Obl.claim") "clean missing submitted claim dispatcher"
  unless dispatcher.levelParams.isEmpty do failureAt (own "Obl.claim") "clean polymorphic claim dispatcher"
  let some (.defnInfo expectedDispatcher) := clean.find? (own "Obl.claim") |
    failureAt (own "Obl.claim") "missing clean claim dispatcher"
  unless dispatcher.type == expectedDispatcher.type && dispatcher.value == expectedDispatcher.value do
    failureAt (own "Obl.claim") "clean structural claim mismatch: dispatcher mismatch"
  let seen ← cleanReferences env clean (own "Obl.claim") dispatcher.type
  let _ ← cleanReferences env clean (own "Obl.claim") dispatcher.value seen
  let expected := fun kind i => do
    let n := name s!"G6Expected.{kind}{i}"
    let some info := clean.find? n | failureAt n "missing clean expected type"
    unless info.levelParams.isEmpty do failureAt n "unbound clean universe"
    return info.type
  for (j, i) in (← get (arr req "claims")).zipIdx do
    let n ← get (str j "name")
    let branch := (mkApp dispatcher.value (mkConst (own ("Obl." ++ n)))).headBeta
    -- Take the actual dispatcher's body, then reduce its generated matcher in
    -- the CLEAN environment. Both sides normalize there, where spec functions
    -- have signatures only. No normalization can read a submitted world body.
    let actual ← withEnv clean (whnf branch)
    let typ ← withEnv clean (whnf (← expected "claim" i))
    unless actual == typ do failureAt (name n) "clean structural claim mismatch"
  for (j, i) in (← get (arr req "models")).zipIdx do
    let n := own (← get (str j "name"))
    let some info := env.find? n | failureAt n "missing model"
    unless info.type == (← expected "model" i) do failureAt n "clean structural model mismatch"
  for (j, i) in (← get (arr req "receipts")).zipIdx do
    let n := own (← get (str j "name"))
    let leaf ← get (str j "leaf")
    let typ := mkApp2 (c "G6.Cert.Receipt") (c ("G6.Cert.Leaf." ++ leaf)) (← expected "receipt" i)
    let some info := env.find? n | failureAt n "missing receipt"
    unless info.type == typ do failureAt n "clean structural receipt mismatch"

def nativeAuxiliary (owners : Array String) (s : String) : Bool := owners.any fun owner =>
  let start := owner ++ "._native.native_decide.ax_"
  let suffix := s.drop start.length |>.toString
  start.isPrefixOf s && !suffix.isEmpty &&
    (suffix.splitOn "_").all (fun p => !p.isEmpty && p.toList.all Char.isDigit)

def nativeEvidence (n : Name) : MetaM Json := do
  let some info := (← getEnv).find? n | failureAt n "missing native constant"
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
  let some (.inductInfo obligationInfo) := (← getEnv).find? (own "Obl") | failureAt (own "Obl") "missing Obl inductive"
  let constructors ← claims.toList.mapM fun j => return own ("Obl." ++ (← get (str j "name")))
  unless obligationInfo.ctors == constructors && obligationInfo.numParams == 0 && obligationInfo.numIndices == 0 &&
      obligationInfo.type == mkSort Level.one && obligationInfo.levelParams.isEmpty && !obligationInfo.isUnsafe do
    failureAt (own "Obl") "structural inventory type mismatch"
  for ctor in constructors do
    let some info := (← getEnv).find? ctor | failureAt ctor "missing obligation constructor"
    unless info.type == obl do failureAt ctor "structural constructor type mismatch"
  let some claimInfo := (← getEnv).find? (own "Obl.claim") | failureAt (own "Obl.claim") "missing claim dispatcher"
  unless claimInfo.type == (← mkArrow obl (mkSort Level.zero)) do
    failureAt (own "Obl.claim") "structural claim dispatcher type mismatch"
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
    let some info := (← getEnv).find? (own n) | failureAt (own n) "missing receipt"
    checked (own n) info.type "axiom"
    checkedNames := checkedNames.push (own n)
  for j in (← get (arr req "models")) do
    let n ← get (str j "name")
    let some info := (← getEnv).find? (own n) | failureAt (own n) "missing model"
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
        failureAt n s!"AXIOM: depends on {safeName ax.toString}"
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
  -- The sole cap is supplied by the fixed Python bridge, not certificate text.
  -- Bind it outside try: assignments inside an exceptional do branch roll back.
  let detailCap := ((args[0]?.bind fun s => (Json.parse s).toOption).bind
    fun j => (do (← field j "detail_cap").getNat?).toOption).getD 0
  try
    unless args.length == 1 do throw (IO.userError "expected one JSON request")
    let req ← IO.ofExcept (Json.parse args[0]!)
    initSearchPath (← findSysroot) ["."]
    -- No loadExts, plugins, initializer execution, parser, elaborator or user code.
    let base ← importModules #[{module := `G6Prelude}] {} (loadExts := false)
    let env ← importModules #[{module := `Proof}] {} (loadExts := false)
    let checks : MetaM Unit := do
      environmentBoundary base env req
      kernelReplay base env
      cleanBoundary base env req
    let (_, _) ← (checks.run' {}).toIO
      {fileName := "<g6-inspector>", fileMap := default} {env := env}
    let ((deps, types), _) ← ((inspect req).run' {}).toIO
      {fileName := "<g6-inspector>", fileMap := default} {env := env}
    out.putStrLn ((reply "" "" deps types).compress)
  catch e =>
    let mut stage := "inspector"
    let raw := e.toString
    let data := (Json.parse raw).toOption
    let identifier := ((data.bind fun j => (str j "identifier").toOption).getD "boundary").take (detailCap / 4)
    let message := (data.bind fun j => (str j "message").toOption).getD "inspector failed"
    if message.startsWith "environment " then stage := "environment boundary"
    if message.startsWith "clean " || message.startsWith "missing clean " ||
        message.startsWith "unbound clean " then stage := "clean boundary"
    let code := if (raw.splitOn "AXIOM:").length > 1 then
      (if (raw.splitOn "sorryAx").length > 1 then "G6_E_LEAN_SORRY" else "G6_E_LEAN_NONSTANDARD_AXIOM")
      else "G6_E_CERTIFICATE_LAYOUT"
    let detail := ((stage ++ ": `" ++ identifier.toString ++ "`: " ++ message).take detailCap).toString
    out.putStrLn ((reply code detail).compress)
  return 0

end G6Inspect

def main := G6Inspect.main
