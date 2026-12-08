# Progression Engine — Design (M4a)

**Status:** signed off on 2026-12-07. The author answered §13's four questions, all as recommended, and agreed with the pushback on D2. Later that day they decided that every exercise keeps a preview, proposed that each athlete sets the weights their own gym has, and confirmed both the preview rule in §5 and the gym weights design in §4. M4b builds exactly this (see [the plan](feedback/2026-10-17-testing-feedback.md), §4), and later changes to the engine's rules start here. Both parts (§10) were built the same day. Points that building part 2 settled are marked *as built*. M4c built the planning screens on top on 2026-12-08 (§14); it changed no rule here.

The engine writes every week of a mesocycle after week 1. Before any training it **projects** them as a preview. After each completed workout it **adjusts** the next week from what you actually lifted, and re-projects the weeks after that. You can take over any week by editing it; the engine then leaves that week alone and builds the following weeks from it.

None of the numbers below are physiology (constitution §4). One step per week (D2) and halving the sets for a strength test (G1) are design decisions. The RPE tolerances (+1 to increase, +2 to decrease on RPE alone) are heuristics you chose from experience on 2026-08-31, and half weight is your definition of a reduced-load week. The engine applies these rules consistently and says which one it used; it doesn't claim they're optimal.

## 1. Why today's engine doesn't work (A2, confirmed in code)

All of these are in `backend/app/application/progression_service.py` unless noted:

- **It skips any week that already has a plan.** Filling every week by hand, as you did, switched it off entirely. This is A2's root cause.
- **It gives every working set the same weight**, the heaviest one lifted in any set, so a pyramid collapses into straight sets.
- **It judges reps against the first working set's rep range only**, so a pyramid's other ranges are ignored.
- **It only writes the next week.** Nothing exists further ahead until you get there.
- **It runs after the workout is already saved**, as a separate step (`session_service.py`). If it fails, the workout counts but the next week is never written.
- **Dumbbells step down from 10 kg to 7.5 kg**, skipping 9 and 8.
- **Its explanation goes into the plan's notes**, which are meant to be yours.

The redesign removes each of these.

## 2. Terms

| Term | Meaning |
|---|---|
| Working set | Any set that isn't a warm-up. Only working sets are judged and progressed. |
| Ladder | The weights your gym has for one type of equipment: your own setting, or the default (§4). |
| Step | One rung up or down the ladder for the exercise's equipment. |
| Trained week | For one exercise, a week whose workout for that exercise's day has been completed. Its plan is history and never changes (the M3 lock). |
| Last normal week (L) | The week before the final week. With a "Normal week" final week, every week is normal. |
| Source | Who owns an exercise-week's plan: `athlete` (you typed or edited it; the engine never changes it), `projected` (the engine, before evidence), or `adjusted` (the engine, from a completed workout). Tracked per exercise-week (Q4). |
| Lifted weight | The weight you logged for a set. Adjustments start from it (Q2). A set with no logged weight uses its target instead. |

## 3. The model: one rule, rerun after every change

For each exercise, the engine walks weeks 2 to N in order. Each week is either **kept** or **computed from the week before it**:

- **Kept:** trained weeks, and weeks you own.
- **Computed:** if the week before is trained, it's *adjusted* from that workout (§6); otherwise it's *projected* from the week before's plan (§5). The final week uses its strategy's rule instead (§7).

The engine only ever writes weeks after the last trained week. It reruns the whole walk for the affected exercises after every change. So the result doesn't depend on the order things happened in, and running it twice changes nothing. Saving week 1, editing a later week, Reset to auto and completing a workout are all the same operation: change an input, rerun the walk.

## 4. Your gym's weights

**Decided 2026-12-07 (your idea).** The weights the engine can choose become a setting for each athlete, because gyms differ:
- Your new gym has 1.25 kg plates, dumbbells every 2 kg above 10 kg, and finer cable steps.
- Your old gym and your friend's go up in 2.5 kg.

One table for everyone would preview and progress in weights your gym doesn't have.

**How you describe them.** For each type of equipment you give one or more tiers, each reading *from X kg, every Y kg*:
- The first tier's X is the lightest weight.
- Y is the jump in total weight. A barbell with 1.25 kg plates goes every 2.5 kg, one plate on each side.
- Equipment you haven't set uses the default, which is today's table:

| Equipment | Default | Gives |
|---|---|---|
| Barbell, Machine | from 5 kg, every 5 kg | 5, 10 … 100, 105 |
| Cable Machine | from 2.5 kg, every 2.5 kg | 2.5, 5, 7.5 … |
| Dumbbell | from 1 kg, every 1 kg; from 10 kg, every 2.5 kg | 1 … 9, 10, 12.5, 15 |
| Bodyweight, Band, Bosu, Kettlebell, Plate, Sled, Other | from 2.5 kg, every 2.5 kg (unverified, as today) | 2.5, 5, 7.5 … |

Your new gym would be set like this, for example:
- Barbell: from 5 kg, every 2.5 kg, giving … 100, 102.5, 105.
- Dumbbells: from 1 kg, every 1 kg, then from 10 kg, every 2 kg, giving … 9, 10, 12, 14.

**How the engine moves on them:**
- **Every weight the engine works out is one your gym has.**
  - A weight that isn't on your ladder is first rounded down onto it, and the decision steps from there.
  - Example: you lifted 12.5 kg dumbbells at your friend's gym, and yours go 10, 12, 14. A hold gives 12, an increase 14 and a decrease 10.
  - A weight already on the ladder isn't affected. Warm-ups are copied exactly as you wrote them.
  - This replaces the earlier rule that a hold keeps an off-ladder weight because you lifted it. That made sense when the ladder was a guess about every gym; now it describes yours.
- **One step up** is the next weight on the ladder, and **one step down** the one before. This fixes the dumbbell bug: 10 → 9, not 7.5.
- **Never below the lightest weight.**
- **Halving for a deload** rounds to the nearest weight on the ladder, and a tie goes to the lighter one. For example, 42.5 kg on a 5 kg barbell ladder becomes 40, and 7.5 kg dumbbells become 7.
- **No weight stays no weight.** If a set's target is blank and nothing was logged, the engine leaves it blank. Bodyweight work progresses in reps, which you choose.
- **Changing your gym's weights reruns the walk** (§9) for the exercises using that equipment. Weeks the engine owns move onto the new ladder; trained weeks and weeks you own keep their numbers.

**Kept small on purpose (agreed 2026-12-07):**
- **One gym per athlete.** At another gym, log what you lifted; the engine rounds it onto your own gym's weights. Saved gyms to switch between can come later, if training elsewhere becomes regular.
- **One ladder per type of equipment, not per machine.** If one machine's stack differs from the rest, log what you lifted and it rounds the same way. Per-exercise ladders can come later if one exercise keeps getting weights its machine doesn't have.
- **Tiers rather than a list of every weight.** They're quicker to type on a phone, and two tiers describe every gym mentioned so far. A gap in a rack, such as no 13 kg pair, can't be described; you log what you lifted.

## 5. Before a workout: projection (D2, F1)

A projected week copies the week before it: warm-ups, rep ranges, set count, set types and tempos stay the same. Only the working sets' weights can change, and they move together, one loadable step at a time, so a pyramid stays a pyramid (D4).

D2 said one step a week. On 2026-12-07 you agreed that this makes absurd previews on light lifts: a 7.5 kg cable lateral raise would be previewed at 25 kg by week 8. You then decided that **every exercise keeps a preview, isolation exercises included**, and dropped both alternatives:
- No preview would stop guiding you through the block.
- A flat preview for isolation exercises would leave some that deserve guidance without it.

**The rule (confirmed 2026-12-07).** Each week the preview adds 5% of the starting weight to a running total. It shows the heaviest weight your gym has that isn't above that total, and it never moves more than one step a week.

- **The starting weight** is the heaviest working set of the last week the engine didn't project: week 1, a week you own, or the week right after a workout. The running total restarts from there.
- **All working sets move together** by the same number of steps as the heaviest one, so a pyramid stays a pyramid.

**A 50 kg overhead press, with 5 kg steps.** 5% of 50 kg is 2.5 kg a week:

| Week | Running total | Heaviest 5 kg step not above it | Preview |
|---|---|---|---|
| 1 | 50 (the start) | | 50 |
| 2 | 52.5 | 50 | 50 |
| 3 | 55 | 55 | 55 |
| 4 | 57.5 | 55 | 55 |
| 5 | 60 | 60 | 60 |
| 6 | 62.5 | 60 | 60 |
| 7 | 65 | 65 | 65 |
| 8 | 67.5 | 65 | 65 |

**A 200 kg bench, with 5 kg steps.** 5% would be 10 kg a week, but the preview moves at most one step a week:

| Week | Running total | Heaviest 5 kg step not above it | At most one step above the week before | Preview |
|---|---|---|---|---|
| 2 | 210 | 210 | 205 | 205 |
| 3 | 220 | 220 | 210 | 210 |
| 4 | 230 | 230 | 215 | 215 |

So the percentage can only slow a preview down; it never pushes it past one step a week. With 2.5 kg steps (1.25 kg plates), the same bench previews 202.5, 205, 207.5.

**Rule of thumb.** A lift moves one step every week once it weighs at least 20 times its step. That's 100 kg with 5 kg steps, 50 kg with 2.5 kg steps, or 40 kg dumbbells with 2 kg steps. At 10 times its step it moves every second week; at 5 times, every fourth week.

**Weeks 2–8 at your old and new gym:**
- The old gym uses the defaults in §4.
- The new gym has barbells every 2.5 kg, and dumbbells every 1 kg to 10 kg, then every 2 kg.
- The new gym's cable at 1.25 kg is a guess at "more granular", for illustration.

| Exercise | Start (kg) | D2 (one step a week), old gym | The rule, old gym | The rule, new gym |
|---|---|---|---|---|
| Bench press (barbell) | 100 | 105, 110 … 135 | the same | 102.5, 105, 107.5, 110, 112.5, 115, 117.5 |
| Bench press (barbell) | 200 | 205, 210 … 235 | the same | 202.5, 205 … 217.5 |
| Overhead press (barbell) | 50 | 55, 60 … 85 | 50, 55, 55, 60, 60, 65, 65 | 52.5, 55, 57.5, 60, 62.5, 65, 67.5 |
| Dumbbell curl | 12.5 (12 at the new gym) | 15, 17.5 … 30 | 12.5, 12.5, 12.5, 15, 15, 15, 15 | 12, 12, 12, 14, 14, 14, 16 |
| Dumbbell lateral raise | 8 | 9, 10, 12.5 … 22.5 | 8, 8, 9, 9, 10, 10, 10 | the same |
| Cable lateral raise | 7.5 | 10, 12.5 … 25 | 7.5 for six weeks, then 10 | 7.5, 7.5, 7.5, 8.75, 8.75, 8.75, 10 |

Reason shown: *"Projected: about 5% a week, in weights your gym has. A preview; it updates after your workouts."*

**Why this shape.**
- **The preview never runs ahead of what the engine could give you.** After a workout the engine increases by one step at most (§6), so a week that earned an increase every time still moves only one step a week. That's also why finer plates make the main lifts' previews slower, 2.5 kg a week instead of 5 kg: a step is smaller, and so are the real increases.
- **On a 100 kg bench with 5 kg steps,** 5% a week is exactly one step, so the main lifts keep D2's preview.
- **Lighter lifts slow down** in proportion to how big their steps are, without the engine needing to know whether an exercise counts as isolation.
- **A pyramid follows its heaviest set.** A barbell 60/70/80 with 5 kg steps is previewed as 60/70/80, 65/75/85, 70/80/90 and 75/85/95 over weeks 2–5.
- **The rate is a heuristic:** one number, easy to change later.

The weeks that matter already understand your reps and RPE: after a workout, the next week only goes up if you hit the top of the rep range at a sensible RPE (§6). The preview is the only part that can't see your reps, which is why it needs its own rule.

## 6. After a workout: the decision (F2)

The inputs are each working set's logged reps, RPE and weight, compared against **that set's own rep range** and the week's target RPE (T). The rules are checked in order, and the first one that matches wins:

| # | When | Decision | Reason shown (example) |
|---|---|---|---|
| 1 | You did a different exercise in this slot (a swap) | Hold (decided 2026-12-07) | "Held: you did Incline Bench instead, so these numbers stay." |
| 2 | Any working set has no reps logged (partial or skipped), even if a logged set missed (settled 2026-11-06) | Hold | "Held: 1 of 3 working sets wasn't logged, so there isn't enough to judge." |
| 3 | Any working set below the bottom of its range | Decrease | "Decreased: set 3 fell short of 8 reps (7)." |
| 4 | Every working set at or above the top of its range, and every logged RPE ≤ T + 1 (or no RPE logged) | Increase | "Increased: you hit the top of the rep range on every working set, at up to RPE 8.5 (target 8)." |
| 5 | Every working set at the top, but some RPE > T + 1 | Hold | "Held: you hit the top of the rep range, but RPE 9.5 was more than 1 above the target of 8." |
| 6 | Reps in range but not all at the top, and every logged RPE ≥ T + 2 (at least one logged) | Decrease | "Decreased: RPE was 10 or more on every working set, 2+ above the target of 8." |
| 7 | Anything else | Hold | "Held: reps were in range at a fitting RPE; let them climb before adding weight." |

Rules 3–7 are today's table. The only change is that each set is judged against its own rep range; today all sets use the first working set's range.

**What the decision does to next week:**

| Decision | Each working set next week |
|---|---|
| Increase | One step up from the weight lifted in that set |
| Hold | The weight lifted in that set |
| Decrease | One step down from the weight lifted in that set |

- A set with no logged weight uses its target instead.
- After a swap (rule 1) the workout says nothing about this exercise, so it counts as nothing logged: next week keeps this week's targets. A reduced-load or strength-test week built from it starts from those targets too (as built).
- The weight is first rounded down onto your gym's ladder (§4). A weight already on it isn't affected.
- Warm-ups are copied unchanged, as are rep ranges, set count, set types and tempos.
- When you lifted something other than the target, the reason says so: *"… based on the 90 kg you lifted (target 100 kg)."* When it wasn't on your ladder, the reason says that too: *"… based on the 12.5 kg you lifted, rounded down to 12, the nearest your gym has below it."*
- The weeks after that are projected from it (§5), up to the final week.
- Extra sets you logged beyond the plan are ignored.
- An exercise with only warm-up sets has nothing to judge, so its weeks are copied unchanged.

## 7. The final week

| Final week | Before week L is trained | After week L is trained |
|---|---|---|
| Normal week | Projected like any other week (§5) | Adjusted like any other week (§6) |
| Reduced load | Every set, warm-ups included, at half of week L's target, rounded to the ladder | Half of what you lifted in week L (its target where nothing was logged), whatever the decision (decided 2026-12-07) |
| Rest | No plan: there are no workouts that week | No plan |
| **Strength test** (new, G1) | Week L's warm-ups unchanged, then its ⌈n/2⌉ heaviest working sets, each one step above week L's target | If week L's decision was a decrease, those sets at the weight you lifted in week L. Otherwise, one step above it (Q5) |

For the strength test, n is the number of working sets in week L. "Heaviest" goes by week L's planned weights, with ties going to the later sets, and the kept sets stay in their original order. That keeps the heavy end (Q5) whichever way a pyramid runs. The kept sets keep their rep ranges, and the target RPE is 10, because the ramp treats the test like a normal final week. For example, 4 straight sets of 100 kg become 2 sets of 105 kg; a 70/75/80 pyramid becomes 80 and 85; an 80/75/70 reverse pyramid becomes 85 and 80; a single set stays a single set.

## 8. Weeks you own, and Reset to auto (D3, Q4)

- Saving any change to an exercise-week's sets makes that whole exercise-week yours (`athlete`). That includes planning it, or adding, editing or removing a set. Editing only its notes doesn't.
- The engine never changes a week you own, and the weeks after it are projected from it. Week 1 is always yours.
- **Reset to auto** hands a week back. The engine recomputes it and every week after it, up to the next week you own. The API came in M4b and the button in M4c (2026-12-08), which asks before handing the week back. It refuses week 1, which is always yours, and trained weeks; when the engine leaves the week without a plan, as in a rest week, it answers with none (as built).
- Removing a week's whole plan works like Reset to auto for weeks 2 and later. Removing week 1's plan (only possible before it's trained) also removes the engine's weeks for that exercise, since there's nothing left to build from. The same goes for an exercise whose week 1 was never planned (as built). Weeks you own stay.

## 9. When it runs, and what it promises

It runs:

1. **When a workout is completed,** for that day's exercises, in the same database transaction as the completion. If the engine fails, the completion fails too and the workout stays in progress (decided 2026-11-06); nothing is half-saved.
2. **When you save a week's sets,** for that exercise's later weeks. This includes week 1 on a draft, so the preview appears straight away.
3. **On Reset to auto,** for that exercise, from that week.
4. **When a draft's length or final week changes,** for every exercise.
5. **When you change your gym's weights,** for the exercises using that equipment, in your drafts and active mesocycle.
6. **When a draft's exercise is swapped** for another one, for that slot, since the new one can use other equipment (as built).
7. **When a library exercise's equipment changes,** for every draft and active mesocycle using it, since its ladder changes (as built).
8. **On every deploy,** for every draft and active mesocycle (`python -m app.replan`, after the migrations and the seed). It first takes over any week the previous version's engine saved as yours: that version keeps serving while Render builds, and keeps running if the deploy fails (as built).

It promises:

- Trained weeks and weeks you own never change.
- The same inputs always give the same plan, and running it again changes nothing.
- Only weights change. Sets, rep ranges, set types and tempos carry forward, except in a strength test week, which halves the working sets.
- **Plans are updated in place**, so set ids don't change. A workout logged offline (M5) still points at the right sets. A strength test week deletes only the sets it drops.
- A week with a workout in progress isn't trained yet, so the engine can still change it. Normally only its weights can change then, since that day's earlier weeks are all trained. If a set it drops was already logged, the workout shows that set as an extra set, and nothing is lost (as built).

## 10. Where the code goes (M4b, in two parts)

M4b is built in two parts. Each is merged and checked on your phone on its own. The ladder is the engine's lowest layer, so it comes first: the engine is then built on your real settings rather than rewired for them later.

### Part 1: your gym's weights (built 2026-12-07)

- **`backend/app/domain/loading.py`:** ladders built from tiers, the defaults, and the moves the engine needs, all with exact decimal arithmetic:
  - `round_down` (a hold), `step_up` (an increase) and `step_down` (a decrease);
  - `nearest` and `half`, for a reduced-load week;
  - `tier_sample`, each tier's first weights for the screen.
- **Data:** a new table, `gym_weight_tiers`, holding athlete, equipment, from weight and step, as exact decimals. An equipment type with no rows uses its default. The migration only creates the table, so no existing data changes.
- **Validation:**
  - 1 to 4 tiers;
  - every number above zero, at most 1000 kg, and with at most 2 decimal places;
  - steps of at least 0.25 kg;
  - each tier starting above the one before.

  The messages are written for you, and the screen shows them as they are.
- **API, for the logged-in athlete only:**
  - `GET /gym-weights` lists every equipment type with its tiers, whether it's the default, and each tier's first weights, with gaps marked: 1, 2, 3 … 9, then 10, 12, 14 ….
  - `PUT /gym-weights/{equipment}` saves tiers, replacing all of that equipment's tiers at once.
  - `DELETE /gym-weights/{equipment}` goes back to the default.
- **App:** a "Gym weights" screen, opened from Home.
  - Each equipment type shows its ladder in words and its first weights, worked out by the server, so you can check them against your gym.
  - Tap Edit to change its tiers. The boxes take a comma or a point as the decimal mark (1,25 or 1.25).
  - "Use the default" asks first.
  - One card is edited at a time, so opening another can't lose unsaved changes.
- **Today's engine isn't changed.** Part 2 replaces it, so your settings take effect then; wiring them into the old engine would be thrown away. Until then, the screen says the engine starts using them in its next update, and part 2 removes that line.

### Part 2: the engine (built 2026-12-07)

- `backend/app/domain/progression.py`: the decision, projection, final-week rules and the walk (§3), on plain data with no database. That's what lets the unit tests below run without one (constitution §3). `decide_progression()` moves here.
- `backend/app/application/progression_service.py`: loads an exercise's weeks, its workouts and your ladder for its equipment, runs the walk, and writes the result in place. Saving or resetting your gym's weights reruns it (§9).
- **Data:**
  - Two new columns: `exercise_prescriptions.source` (`athlete`, `projected` or `adjusted`; default `athlete`) and `exercise_prescriptions.reason` (text).
  - The seed adds `strength_test` to the final-week options.
  - Migration: rows the old engine wrote (notes starting "Auto-progressed:") become `adjusted`, and their text moves from notes to reason. In drafts and the active mesocycle, every other untrained week 2+ becomes `projected`, so the engine takes it over (decided 2026-12-07). Week 1, trained weeks and finished mesocycles stay `athlete`.
  - The migration also recomputes drafts' weekly RPE targets with halves rounded up (decided 2026-12-07). Started and finished mesocycles keep the targets they were planned with.
  - A new deploy step, `python -m app.replan`, runs after the seed and reruns the walk for every draft and active mesocycle. Weeks the migration handed to the engine get their new numbers straight away, instead of after that day's next workout. It writes only what changed, so later deploys do nothing unless a new version changes the rules; it then applies them to every week the engine owns.
- **API:** source and reason on every prescription, and a new `POST /exercise-prescriptions/{id}/reset`.
- **App, in M4b:**
  - "Strength test" joins the Final week list.
  - After you save a week, the planning screen fetches that week and every week after it, since the engine has just rebuilt them (as built).
  - The "Copy week 1 to all still-unplanned weeks" button goes. The engine now fills those weeks, and the copies would become weeks you own, which would block it. That reverses the 2026-09-15 copy-forward decision, which M4b will log.
  - Everything else in the planning screens is M4c.

## 11. Worked example

A 5-week barbell bench block with a strength test as the final week. Week 1 (yours) is a 60 kg × 5 warm-up, then 3 working sets of 100 kg × 8–10. The target RPEs by week are 7, 8, 9, 9 and 10, with halves rounded up. The warm-up stays 60 × 5 in every week. It uses the default barbell ladder (5 kg steps). On 100 kg, 5% a week is exactly one step, so the preview matches D2.

| Moment | Week 2 | Week 3 | Week 4 | Week 5 (test) |
|---|---|---|---|---|
| Draft, after saving week 1 | 105 | 110 | 115 | 2 × 120 |
| Week 1 done: 10/10/9 reps at RPE 7/7.5/8 → hold (one set short of the top) | 100 | 105 | 110 | 2 × 115 |
| Week 2 done at 100: 10/10/10 at RPE 8/8/9 → increase (every RPE ≤ 9) | trained | 105 | 110 | 2 × 115 |
| Week 3 done at 105: 9/8/8 at RPE 9/9.5/9.5 → hold (in range, RPE close to the target of 9) | trained | trained | 105 | 2 × 110 |
| Week 4 done at 105: 10/10/10 at RPE 9/9/10 → increase | trained | trained | trained | 2 × 110 |

Had week 4 been a decrease, the test would have stayed at 2 × 105.

## 12. Test list (F4)

### Unit tests, with no database

**Ladders** (part 1)
- **L1. Barbell and machine defaults:** 100 → 105 up, 95 down.
- **L2. Cable default:** 30 → 32.5 up, 27.5 down.
- **L3. Dumbbell default:** 8 → 9 up, 7 down. 9 → 10 up. 10 → 12.5 up, 9 down (today: 7.5). 12.5 → 10 down.
- **L4. Other equipment default:** 20 → 22.5 up, 17.5 down.
- **L5. Floor:** a barbell at 5 kg and a dumbbell at 1 kg don't go lower. On your own ladder, its lightest weight is the floor.
- **L6. Deload rounding:** ties go lighter. 85 kg barbell → 40; 15 kg dumbbells → 7.
- **L7. Your own tiers (the new gym):**
  - a barbell every 2.5 kg: 100 → 102.5 up, 97.5 down;
  - dumbbells every 1 kg to 10 kg, then every 2 kg: 9 → 10 → 12 → 14 up, and 12 → 10 down.
- **L8. Round down first:**
  - 102 on the default barbell ladder: a hold gives 100, an increase 105, a decrease 95;
  - 12.5 dumbbells on the new gym's ladder: a hold gives 12, an increase 14, a decrease 10.
- **L9. Tiers that don't line up:** from 1 kg every 2 kg, then from 10 kg every 5 kg, gives 1, 3, 5, 7, 9, 10, 15.
- **L10. Validation:** refused are no tiers, more than 4, a number of zero or below, one over 1000 kg, one with more than 2 decimal places, one that isn't a number, a step under 0.25 kg, and tiers out of order.

**Target RPE**
- **R1. Halves round up:** 8 weeks with a reduced-load final week ramp 7, 8, 8, 9, 9, 10, 10, then nothing for the deload week; 5 weeks with a strength test ramp 7, 8, 9, 9, 10.

**Projection**
- **P1. The 5% rule:** every row of §5's tables, for both gyms, plus every equipment type over 4, 8 and 12 weeks, including the dumbbell tier at 10 kg. The arithmetic must be exact: 12.5 kg grown by 20% lands on 15, not just under it.
- **P2. Pyramid on a barbell:** 60/70/80 → 60/70/80, 65/75/85, 70/80/90, 75/85/95 over weeks 2–5, following the 80 kg top set.
- **P3. Warm-ups:** 20 × 10 and 40 × 6 are copied unchanged into every normal week.
- **P4. No weight in week 1:** later weeks stay blank, with reps, set types and tempos copied.
- **P5. Reduced load:** 8 weeks, barbell from 100. Weeks 2–7 are 105 to 130; week 8 is 65, with a 60 kg warm-up becoming 30.
- **P6. Rest:** 12 weeks, dumbbells from 8. Weeks 2–11 are 8, 8, 9, 9, 10, 10, 10, 10, 10, 10. Week 12 has no plan, and an engine-made plan left there is removed.
- **P7. Strength test:**
  - a 40 kg warm-up plus 70/75/80 → 40, then 80 and 85;
  - a reverse pyramid, 80/75/70 → 85 and 80 (the heavy end comes first here);
  - 4 × 100 → 2 × 105;
  - 1 working set stays 1 set.
- **P8. Normal final week:** projected like any other week.
- **P9. Carrying forward:** rep range, set type and tempo come from the week before, including after a manual change.
- **P10. One step a week at most:** a 200 kg leg press goes 205, 210, 215, though 5% would allow more. With 2.5 kg steps, a 200 kg bench goes 202.5, 205, 207.5.
- **P11. Counting restarts:** after a workout sets week 3 to 105 kg on a barbell, week 4 is 110 (5% of 105, rounded down to a step).
- **P12. A start that isn't on your ladder:** 12.5 kg dumbbells typed into week 1, on the new gym's ladder, preview 12, 12, 14 for weeks 2–4.

**Decision.** Unless noted: 3 straight sets of 8–10 at 100 kg, target RPE 8, barbell.
- **D1.** 10/10/10 at RPE 8/8/9 → increase → 105.
- **D2.** 10/10/10 at RPE 8/9/9.5 → hold → 100.
- **D3.** 10/9/7 → decrease → 95, even at a low RPE.
- **D4.** 9/9/8 at RPE 10/10/10.5 → decrease.
- **D5.** 9/9/8 at RPE 10/9.5/10 → hold, because one set is under 10.
- **D6.** 9/9/9 at RPE 8 → hold.
- **D7.** 10/10/10 with no RPE logged → increase.
- **D8.** Lifted 90 kg against a 100 kg target, 10/10/10 at RPE 7 → increase → 95 (not 105), and the reason names both weights.
- **D9.** Pyramid with targets 60/70/80, lifted 60/70/75, every set at the top → 65/75/80, each set from its own lifted weight.
- **D10.** Ranges 12–15/8–10/4–6: reps 15/10/6 → increase; reps 15/10/3 → decrease.
- **D11.** Sets 1–2 logged at the top, set 3 not logged → hold. Set 3 keeps its target.
- **D12.** Set 1 at 5 reps, sets 2–3 not logged → hold (the partial rule comes first).
- **D13.** Nothing logged for the exercise → hold → next week = this week's targets.
- **D14.** Exercise swapped → hold.
- **D15.** A warm-up done for 4 reps against its 10-rep range doesn't count as a miss, and warm-ups are copied unchanged.
- **D16.** An exercise with only warm-up sets → copied unchanged.
- **D17.** Extra sets beyond the plan are ignored.
- **D18.** Bodyweight, with no weights anywhere → the decision is made and the weights stay blank.
- **D19.** Dumbbells lifted at 12.5 kg at another gym, 10/10/10 at RPE 8, against your ladder of 10, 12, 14 → increase → 14. On a hold → 12, and the reason says 12.5 kg was rounded down.

**The walk.** 4 weeks, normal final week, from 100 kg unless noted.
- **C1.** Week 1 increase → week 2 at 105 (adjusted), weeks 3–4 at 110 and 115 (projected).
- **C2.** Week 2 hold at 105 → week 3 at 105, week 4 at 110.
- **C3.** You set week 3 to 120. After a week 1 increase: week 2 at 105, week 3 stays at 120, week 4 at 125.
- **C4.** Reset to auto on week 3 → 110, and week 4 → 115.
- **C5.** Reset to auto on the week right after a trained week → recomputed from that workout, giving the same value as before.
- **C6.** A trained week is never rewritten.
- **C7.** Running the walk twice changes nothing. Running it after each event gives the same plan as running it once at the end.
- **C8.** Removing week 1 on a draft removes the engine's weeks; weeks you own stay.
- **C9.** Reduced load: week 3 lifted at 110 → week 4 at 55, whatever the decision.
- **C10.** Strength test: a decrease in week L → the test at week L's lifted weight; a hold or increase → one step above it.
- **C11.** Rest: week N gets no plan, and the mesocycle completes after week L's workouts.
- **C12.** Changing a draft's length or final week re-projects every exercise.
- **C13.** Exercises on different days, and the same exercise on two days, have independent chains.

### API tests, with a database

- **I1.** Completing a workout regenerates only that day's exercises, in the same transaction. If the engine raises, the workout stays in progress and nothing is written.
- **I2.** Set ids of regenerated weeks don't change. A strength test week deletes only its surplus sets.
- **I3.** Saving any set of a week makes that exercise-week `athlete`; editing only its notes doesn't.
- **I4.** Reset to auto is owner-only (404 for anyone else), refuses week 1 and trained weeks (409), and returns the recomputed week.
- **I5.** Prescriptions in API responses carry source and reason.
- **I6.** On a draft, saving week 1 projects weeks 2 to N immediately.
- **I7. A2 regression:** a mesocycle whose later weeks already exist still adjusts after a workout.
- **I8.** Migration and replan:
  - old engine rows become `adjusted`, with their text moved to reason;
  - untrained weeks 2+ of drafts and the active mesocycle become `projected`;
  - week 1, trained weeks and finished mesocycles stay `athlete`;
  - drafts' RPE targets are recomputed, while started mesocycles keep theirs;
  - `strength_test` exists after the seed;
  - the replan step recomputes the projected weeks, and a second run changes nothing;
  - the replan step takes over weeks the previous version's engine wrote after the migration (as built).
- **I9.** An abandoned workout regenerates nothing.
- **I10. Gym weights are per athlete** (part 1): each athlete reads and changes only their own, from the login token, and one athlete's settings never change another's numbers.
- **I11. Saving gym weights** (part 1): invalid tiers are a 422, and going back to the default removes the athlete's rows for that equipment.
- **I12. The gym weights migration** (part 1): it creates an empty table and leaves existing data unchanged; undo and redo are clean.
- **I13. Changing gym weights reruns the walk** (part 2): weeks the engine owns move onto the new ladder, while trained weeks and weeks you own don't change.

## 13. Decisions (2026-12-07)

You answered the four questions, all as recommended:

1. **Later weeks you'd already typed in go to the engine.** This covers untrained weeks 2+ in drafts and the active mesocycle (§10). You'd typed them because the engine never filled them (A2).
2. **A swapped exercise holds** (§6, rule 1), because that workout says nothing about the planned exercise.
3. **A reduced-load week is half of what you lifted in week L** (§7), for the same reason as Q2: it's the weight you actually handled.
4. **The RPE ramp rounds halves up**, so an 8-week block with a reduced-load final week ramps 7, 8, 8, 9, 9, 10, 10 instead of 7, 8, 8, 8, 9, 10, 10. This applies to new mesocycles and drafts; started ones keep their targets (§10).

Later the same day you decided:

5. **Every exercise keeps a preview, isolation exercises included** (§5). Both alternatives are dropped.

You also proposed that each athlete sets the weights their gym has. That's designed in §4 and built as the first part of M4b (§10).

**Confirmed the same day, which signed off M4a:**
- **The preview rule in §5,** worked through week by week. The cap covers your 200 kg concern: a preview moves at most one step a week, so with 5 kg steps 200 kg goes to 205 then 210, never 210 then 220.
- **Your gym's weights (§4):**
  - tiers per equipment type, with today's table as the default;
  - every weight the engine works out is on your ladder, with weights off it rounded down first;
  - one gym per athlete, and one ladder per type of equipment;
  - built as the first part of M4b.

## 14. Not in M4b

- **Only weight changes.** Reps and sets don't progress; volume progression is still deferred (brief §3, Open).
- **The defaults stay as today's table,** including 2.5 kg steps for equipment nobody has checked. Kettlebells really come in 4 kg jumps; you can now set that yourself.
- **One gym per athlete, and one ladder per type of equipment** (§4). Saved gyms to switch between, and ladders per machine, can come later.
- **The 5% rate isn't a setting.** It's one constant; making it yours is easy if it's ever wrong for you.
- **Light lifts can still bounce between two weights.**
  - Once an increase is earned (§6), it's a whole step even when that's a big jump (7.5 → 10 kg on a cable). If the reps then drop below the range, the next week comes back down.
  - Finer steps make the jump smaller: with 1.25 kg cable steps it's 7.5 → 8.75.
  - Letting reps climb before the weight goes up would fix this properly. That belongs with volume progression, which is deferred.
- **M6:** carrying the strength test result into the next block (G2), offering to start the next draft (G3), and Restart.
- **M4c, the planning screens (built 2026-12-08):**
  - week-1-only input, with projected weeks labelled as previews (C3);
  - faster set entry (C4);
  - editing from the viewer, with Reset to auto (D-2);
  - reasons on the workout page (E1), and on the planning screens.
  - The app now saves a week's sets in one request, `PUT /exercise-prescriptions/{id}/sets`, so the walk runs once per save rather than once per set. The per-set routes stay for app versions from before M4c.
- **M5, offline conflicts.** Updating in place keeps set ids stable. What to do when a workout logged offline was planned against targets the engine has since changed is M5's question.
