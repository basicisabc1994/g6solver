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
