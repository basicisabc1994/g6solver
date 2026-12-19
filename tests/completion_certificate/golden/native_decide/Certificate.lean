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

namespace G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75
inductive Obl where
  | n1_model | n1_conforms | n2_refuses | caller_render | caller_export | calibration
  deriving _root_.DecidableEq, _root_.Repr
opaque Observed : _root_.Nat → Prop
def discount (t p : _root_.Nat) : _root_.Nat := t - t * p / 100
def Obl.claim : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl → Prop
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_model      => ∀ t p : _root_.Nat, _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount t p ≤ t
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_conforms   => _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 1000 15 = 850 ∧ _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Observed 1
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n2_refuses    => _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Observed 2
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.caller_render => _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Observed 3
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.caller_export => _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Observed 4
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.calibration   => _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Observed 5
axiom r_5c1e : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim .n2_refuses)
axiom r_77aa : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim .caller_render)
axiom r_obs1 : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Observed 1)
axiom r_cal1 : _root_.G6.Cert.Receipt _root_.G6.Cert.Leaf.tested (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim .calibration)
theorem native_zero : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 0 0 = 0 := by native_decide
theorem n1_model_proof : ∀ t p : _root_.Nat, _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount t p ≤ t :=
-- G6_CERT_MODEL_BEGIN G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_model_proof
by
  intro t p
  by_cases h : _root_.And (t = 0) (p = 0)
  case pos =>
    rcases h with ⟨rfl, rfl⟩
    exact _root_.Nat.le_of_eq _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.native_zero
  case neg =>
    unfold _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount
    omega
-- G6_CERT_MODEL_END G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_model_proof
theorem n1_value : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.discount 1000 15 = 850 :=
-- G6_CERT_MODEL_BEGIN G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_value
by decide
-- G6_CERT_MODEL_END G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_value
theorem ev_n1_model : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.proved (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_model) := .proof _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_model_proof
theorem ev_n1_conforms : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.tested (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_conforms) :=
  .both (.weaken (by decide) (.proof _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.n1_value)) (.receipt _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.r_obs1)
theorem ev_n2_refuses : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.tested (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n2_refuses) := .receipt _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.r_5c1e
theorem ev_caller_render : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.tested (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.caller_render) := .receipt _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.r_77aa
theorem ev_calibration : _root_.G6.Cert.Ev _root_.G6.Cert.Strength.tested (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.calibration) := .receipt _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.r_cal1

def certificate : (o : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl) → _root_.G6.Cert.Status (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.claim o)
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_model      => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.proved _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n1_conforms   => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_conforms
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.n2_refuses    => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n2_refuses
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.caller_render => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_caller_render
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.caller_export => _root_.G6.Cert.Status.notEstablished _root_.G6.Cert.Reason.noCheck
  | _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl.calibration   => _root_.G6.Cert.Status.discharged _root_.G6.Cert.Strength.tested _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_calibration
def floor : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl → _root_.G6.Cert.Strength
  | _ => .tested
def mayStayOpen (tier : _root_.Nat) : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl → _root_.Bool
  | .caller_export => tier ≤ 1
  | _ => false
def ok (tier : _root_.Nat) (o : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl) : _root_.Bool :=
  match _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.certificate o with
  | .discharged s _ => decide (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.floor o ≤ s)
  | .notEstablished _ => _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.mayStayOpen tier o
theorem tier1_ok : ∀ o : _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.Obl, _root_.Eq (_root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ok 1 o) _root_.Bool.true := by intro o; cases o <;> rfl
end G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75

-- G6_CERT_AXIOMS_BEGIN 0123456789abcdef0123456789abcdef
#print "G6_CERT_CHECK_0123456789abcdef0123456789abcdef_BEGIN"
#version
#print axioms _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_model
#print axioms _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n1_conforms
#print axioms _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_n2_refuses
#print axioms _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_caller_render
#print axioms _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.ev_calibration
#print axioms _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.certificate
#print axioms _root_.G6Cert.s22aa0f1b23eda21df232d72fd01d0348fb400ce91777afbe8eb719d151ad9a75.tier1_ok
#print "G6_CERT_CHECK_0123456789abcdef0123456789abcdef_END"
-- G6_CERT_AXIOMS_END 0123456789abcdef0123456789abcdef
