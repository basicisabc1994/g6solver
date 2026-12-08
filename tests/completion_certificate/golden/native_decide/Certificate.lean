namespace G6.Cert
inductive Strength where
  | assumed | opinion | judged | tested | bounded | proved
  deriving DecidableEq, Repr
def Strength.rank : Strength → Nat
  | .assumed => 0 | .opinion => 1 | .judged => 2 | .tested => 3 | .bounded => 4 | .proved => 5
instance : LE Strength := ⟨fun a b => a.rank ≤ b.rank⟩
instance (a b : Strength) : Decidable (a ≤ b) := inferInstanceAs (Decidable (a.rank ≤ b.rank))

/-- The strengths a receipt can carry. There is no `proved` here. -/
inductive Leaf where
  | assumed | opinion | judged | tested | bounded
  deriving DecidableEq, Repr
def Leaf.strength : Leaf → Strength
  | .assumed => .assumed | .opinion => .opinion | .judged => .judged
  | .tested => .tested | .bounded => .bounded

/-- "G6 holds a receipt of this strength for `p`". Opaque: nothing follows from it. -/
opaque Receipt (l : Leaf) (p : Prop) : Prop

inductive Ev : Strength → Prop → Prop where
  | proof   {p : Prop} : p → Ev .proved p
  | receipt {l : Leaf} {p : Prop} : Receipt l p → Ev l.strength p
  | weaken  {s t : Strength} {p : Prop} : t ≤ s → Ev s p → Ev t p
  | both    {s : Strength} {p q : Prop} : Ev s p → Ev s q → Ev s (p ∧ q)

/-- Evidence at strength `proved` is a real proof: no receipt can be behind it. -/
theorem Ev.sound_of_proved : ∀ {s : Strength} {p : Prop}, Ev s p → s = .proved → p := by
  intro s p e
  induction e with
  | proof h => intro _; exact h
  | @receipt l _ r => intro h; cases l <;> simp [Leaf.strength] at h
  | @weaken s t _ hle _ ih =>
      intro h; subst h
      cases s <;> first | exact ih rfl | exact absurd hle (by decide)
  | both _ _ ih1 ih2 => intro h; exact ⟨ih1 h, ih2 h⟩

inductive Reason where
  | noCheck | checkNotRun | insensitive | outsideView | unconfirmed | contested | unmeasured | outOfRange
  deriving Repr, DecidableEq

inductive Status (p : Prop) : Type where
  | discharged (s : Strength) (e : Ev s p)
  | notEstablished (why : Reason)
end G6.Cert

namespace Change
open G6.Cert
inductive Obl where
  | n1_model | n1_conforms | n2_refuses | caller_render | caller_export | calibration
  deriving DecidableEq, Repr
opaque Observed (what : String) : Prop
def discount (t p : Nat) : Nat := t - t * p / 100          -- the model of the pure core
def Obl.claim : Obl → Prop
  | .n1_model      => ∀ t p : Nat, discount t p ≤ t
  | .n1_conforms   => discount 1000 15 = 850 ∧ Observed "apply_discount(1000, 15) returned 850"
  | .n2_refuses    => Observed "check 5c1e holds on artifact 9f2b"
  | .caller_render => Observed "check 77aa holds on artifact 9f2b"
  | .caller_export => Observed "caller reports.export.monthly_summary keeps its behaviour"
  | .calibration   => Observed "escape bound for class py-small-patch is under the tier 1 bar"
axiom r_5c1e : Receipt .tested (Obl.claim .n2_refuses)
axiom r_77aa : Receipt .tested (Obl.claim .caller_render)
axiom r_obs1 : Receipt .tested (Observed "apply_discount(1000, 15) returned 850")
axiom r_cal1 : Receipt .tested (Obl.claim .calibration)
theorem native_zero : discount 0 0 = 0 := by native_decide
theorem n1_model_proof : ∀ t p : Nat, discount t p ≤ t :=
-- G6_CERT_MODEL_BEGIN Change.n1_model_proof
by
  intro t p
  by_cases h : And (t = 0) (p = 0)
  case pos =>
    rcases h with ⟨rfl, rfl⟩
    exact Nat.le_of_eq native_zero
  case neg =>
    unfold discount
    omega
-- G6_CERT_MODEL_END Change.n1_model_proof
theorem n1_value : discount 1000 15 = 850 :=
-- G6_CERT_MODEL_BEGIN Change.n1_value
by decide
-- G6_CERT_MODEL_END Change.n1_value
theorem ev_n1_model : Ev .proved (Obl.claim .n1_model) := .proof n1_model_proof
theorem ev_n1_conforms : Ev .tested (Obl.claim .n1_conforms) :=
  .both (.weaken (by decide) (.proof n1_value)) (.receipt r_obs1)
theorem ev_n2_refuses : Ev .tested (Obl.claim .n2_refuses) := .receipt r_5c1e
theorem ev_caller_render : Ev .tested (Obl.claim .caller_render) := .receipt r_77aa
theorem ev_calibration : Ev .tested (Obl.claim .calibration) := .receipt r_cal1

def certificate : (o : Obl) → Status o.claim
  | .n1_model      => .discharged .proved ev_n1_model
  | .n1_conforms   => .discharged .tested ev_n1_conforms
  | .n2_refuses    => .discharged .tested ev_n2_refuses
  | .caller_render => .discharged .tested ev_caller_render
  | .caller_export => .notEstablished .noCheck
  | .calibration   => .discharged .tested ev_calibration
def Obl.floor : Obl → Strength
  | _ => .tested
def mayStayOpen (tier : Nat) : Obl → Bool
  | .caller_export => tier ≤ 1
  | _ => false
def ok (tier : Nat) (o : Obl) : Bool :=
  match certificate o with
  | .discharged s _ => decide (o.floor ≤ s)
  | .notEstablished _ => mayStayOpen tier o
theorem tier1_ok : ∀ o, ok 1 o = true := by intro o; cases o <;> rfl
end Change

-- G6_CERT_AXIOMS_BEGIN 0123456789abcdef0123456789abcdef
#print "G6_CERT_CHECK_0123456789abcdef0123456789abcdef_BEGIN"
#version
#print axioms _root_.Change.ev_n1_model
#print axioms _root_.Change.ev_n1_conforms
#print axioms _root_.Change.ev_n2_refuses
#print axioms _root_.Change.ev_caller_render
#print axioms _root_.Change.ev_calibration
#print axioms _root_.Change.certificate
#print axioms _root_.Change.tier1_ok
#print "G6_CERT_CHECK_0123456789abcdef0123456789abcdef_END"
-- G6_CERT_AXIOMS_END 0123456789abcdef0123456789abcdef
