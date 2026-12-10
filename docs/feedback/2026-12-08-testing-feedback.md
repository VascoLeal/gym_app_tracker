# Testing Feedback — 2026-12-08

_Source: the author's phone testing after M4c, sent 2026-12-08 and triaged the same day, with no code changed. Read this together with [`constitution.md`](../constitution.md), [`project-brief.md`](../project-brief.md) and the first round, [`2026-10-17-testing-feedback.md`](2026-10-17-testing-feedback.md). That file's process (§0) and Definition of Done (§5) apply here unchanged._

**Status:** ☐ todo · ◐ in progress · ☑ done.

**Labels:** **Agreed** means the author asked for it and there's no reason to push back. **Proposed** means my suggestion for how to do it, or a call the author hasn't made yet; §3 asks about each one that needs an answer.

---

## 1. What the code check found

Four things the list didn't say:

1. **A draft's name, length and final week can't be changed anywhere in the app (#10).** The API already accepts these changes (`PATCH /mesocycles/{id}`), and the app's API client has an `editMesocycle` function, but no screen calls it. So the brief's "editable while a draft" was true only of the API. Renaming the active mesocycle, which the brief also allows, can't be done either, for the same reason.
2. **Two refusals show internal ids (#11).** Starting a draft while another mesocycle is active says "Athlete already has an active mesocycle (id=11)". Starting a workout while one is open says "A session is already in progress (id=…)". Both messages were written for API clients, and the app shows server messages as they are.
3. **New exercises would never reach production (#15).** The seed adds its example exercises only to an empty library, and production's library isn't empty. M2 found the same bug in the muscle seed.
4. **The Gym weights explanation lives in the edit form (#13).** That's why every type's Edit repeats it, barbell example included.

## 2. Items

Numbers in brackets (#n) refer to the author's list in the appendix.

### A. Workout page

**A1. Notes take too much room (#1).** ☑ Built 2026-12-08 (N1). After the phone check, "+ Note" moved onto the set's heading line, at its right end, at the author's request. After N2's check, the same button reads "− Note" while the box is open and closes it again, dropping what was typed (2026-12-09). _Proposed:_ a small "+ Note" button under the inputs opens the box. The box is one line and smaller than the number boxes. Notes already logged show as they do now.

**A2. Collapse exercises (#8).** ☑ Built 2026-12-08 (N1), as proposed. "Collapse all" shows only with two or more exercises, and reads "Expand all" once every one is collapsed. _Proposed:_
- Tapping an exercise's name collapses its sets, leaving the name and "2/4 sets"; tapping again opens them.
- A "Collapse all" button at the top shows the whole workout at a glance.
- Exercises with every set logged start collapsed when the page opens. They don't collapse the moment the last set is logged, so a card doesn't jump away under your thumb.

**A3. Correct a logged set (#12).** ☑ Built 2026-12-08 (N1), with Q1 answered as recommended. On the workout page a logged set is tapped to change it; in the viewer, each set of a completed workout has a Change or Log button. Logged values are now checked too (weight 0–1000 kg, reps 0–100, RPE 1–10), so a slip such as 85 for RPE 8.5 is refused instead of cutting next week's weight.
- _Agreed:_ during a workout, tap a logged set to change its weight, reps, RPE or note, or to remove it, which makes it unlogged again. Removing asks first.
- _Proposed (Q1):_ the same for workouts already completed in the active mesocycle, from the viewer's Workouts list, including logging a set you forgot.
  - The engine then redoes the weeks it owns from the corrected numbers, exactly as if they'd been logged right the first time. That's cheap, because the engine already reruns from all history after every change (M4a's design).
  - The effect is limited: the engine builds each week from the week before it, so a correction only changes later weeks that aren't trained yet.
  - Finished mesocycles stay locked.
- **Reversal:** M1 (2026-11-23) refused any change to a completed workout, "since that history already fed the engine". The M4b engine reruns from history, which removes that reason.
- **For M5:** offline logging will have to queue corrections as well as new sets. Each correction targets one logged set by its id, which keeps it replayable.

### B. Planning

**B1. Change a draft's details (#10, finding 1).** ☑ Built 2026-12-08 (N2), as proposed. "Edit details" sits under a draft's name in the builder, and "Rename" under the running mesocycle's name in the viewer. Shortening asks first only about plans the athlete made; the engine's weeks go without asking, since it would rebuild them. _Proposed:_
- An "Edit details" form on a draft, for its name, length and final week.
- Renaming the active mesocycle from the viewer.
- Shortening a draft removes the weeks past its new end. If any of them is yours, it asks first.

**B2. Messages that name things (#11, finding 2).** ☑ Built 2026-12-08 (N2). After the phone check, the start refusal states the rule and how to stop the running mesocycle: "Only one mesocycle can run at a time, and “Push/Pull block” is running. Stop it first (Home → View mesocycle → Stop mesocycle), then start this one." (2026-12-09). A workout in progress reads "The Push A workout is already in progress. Continue it instead.", and Home reloads after a refused start, so its button turns into Continue Workout. The sweep covered every refusal the app can show, including not-found ones ("Training day not found.") and a second tap on Complete ("This workout is already completed."). _Agreed:_
- "Push/Pull block is already running. Stop it before starting this one."
- The same for a workout in progress, naming its day.
- A sweep of the other refusals the app can show, for internal words such as "Mesocycle is 'active', not draft".

**B3. Remove "All sets at once" (#2).** ☑ Built 2026-12-08 (N2). _Agreed._ This reverses that part of M4c (C4): most exercises mix set types, tempos and reps, so the shared row was usually empty. Duplicate, and Add set copying the previous set, both stay.

**B4. Labels on the set type and tempo boxes (#3).** ☑ Built 2026-12-08 (N2). _Agreed:_ "Set type" and "Tempo" above them, like "Min reps", and the tempo choices read Normal, Slow, Explosive, Paused. Elsewhere tempo still reads "slow tempo", since there's no label there to say what it is.

**B5. Length from 1 to 52 weeks, 4 by default (#4).** ☑ Built 2026-12-08 (N2), with Q3 answered as recommended. A block with a single training week (1 week, or 2 ending in a deload) targets RPE 7: there's nothing to ramp over, so it stays at the ramp's start, as every block's week 1 does. At length 1 the Final week box shows Normal and can't be changed, and going back to a longer length restores what was chosen.
- _Proposed (Q3):_ 1–52, with one rule: a 1-week mesocycle can only end Normal. Its only week is week 1, which you plan yourself, so there's no separate last week to deload or test.
- No migration is needed: nothing in the database enforces 4–12.
- **Reversal** of the 4–12 range (2026-08-29).
- ⚠️ **Long blocks:** the preview keeps growing about 5% a week, one step at most, so the late weeks of a 20-week block preview far above what you'll lift. It's a preview: after each workout, the next week is reset from what you actually lifted.

**B6. Final-week names (#5, #6).** ☑ Built 2026-12-08 (N2), as agreed. A final week's heading in a plan uses the same names ("Week 8 · Rest"); a normal final week has no heading of its own. _Agreed:_ one set of names everywhere: Normal, Reduced load, Rest, Strength test. They appear in the Final week list, in the line under a mesocycle's name ("4 weeks · Final week: Rest · Draft") in the builder and the viewer, and on Home's draft cards.

**B7. Mixed plans read as a list (#7).** ☑ Built 2026-12-08 (N2), with Q4 answered as recommended: one function groups the sets for both screens. After the phone check, every line names its set type and tempo, Straight and Normal included, separated by "·": "3 sets of 50 kg × 8–10 · superset · slow tempo" (2026-12-09). _Proposed (Q4):_ one line per group of identical sets, wherever a week's plan is summarised (the Prescriptions tab and the viewer). A plan with one group stays one line, as "Week 4: 2 sets of 26 kg × 8–12 superset" does now. A mixed one reads:

```
Week 4:
20 kg × 8 warm-up paused tempo
40 kg × 5 warm-up paused tempo
3 sets of 50 kg × 8–10 superset slow tempo
```

### C. Home and Gym weights

**C1. Collapse Drafts and History on Home (#9).** ☑ Built 2026-12-09 (N3), as proposed. The choice is kept in the phone's storage, like the login token. _Proposed (Q2):_
- Tapping the Drafts or History heading collapses the section, which then shows its count ("Drafts · 3").
- History starts collapsed and Drafts open. After that, Home remembers your choice on each phone.
- I'd keep them on Home rather than give them their own pages. Collapsing gives the same short Home without another screen to go back and forth from.

**C2. Gym weights texts (#13, finding 4).** ☑ Built 2026-12-09 (N3), with the hints as proposed (Q6). Band and Bosu each get the shared hint worded for one type. _Agreed:_ your text under the title:

> The weights your gym has for each type of equipment, so the plan only suggests weights you have available to load.
> The first tier's "From" is the lightest weight.
> "Every" is the jump in total weight.
> Each tier runs until the next one starts.

In each type's edit form, a hint for that type only. _Proposed wording (Q6), to check against your gym:_

| Type | Hint |
|---|---|
| Barbell | With 1.25 kg plates, a barbell goes up 2.5 kg: one plate on each side. |
| Dumbbell | Dumbbells every 1 kg up to 10 kg, then every 2 kg, are two tiers: from 1 kg every 1 kg, and from 10 kg every 2 kg. |
| Cable Machine | A stack goes up one plate at a time, and a small add-on weight makes the step smaller. With 5 kg plates and a 2.5 kg add-on: every 2.5 kg. |
| Machine | Pin-loaded machines go up by their stack's plates. On plate-loaded ones, two 1.25 kg plates add 2.5 kg. |
| Kettlebell | Kettlebells often jump 4 kg: from 8 kg, every 4 kg. |
| Plate | For exercises that hold one plate: for example from 5 kg, every 5 kg. |
| Sled | The empty sled counts: for example from 20 kg, every 10 kg. |
| Bodyweight | For weight you add with a belt or a vest: for example from 2.5 kg, every 2.5 kg. |
| Band, Bosu | These aren't measured in kg, so there's usually nothing to set. |
| Other | No hint. |

**C3. A shorter Gym weights page (#14).** ☑ Built 2026-12-09 (N3). Choosing a type from the list opens its form under the list, with the default filled in; Save makes it a card and Cancel puts it back. _Proposed:_ the types you've set for your gym show as cards, as now. Every other type sits in one "Set weights for…" list, which opens that type's card with its default. A new athlete sees only the explanation and the list.

### D. Exercise library

**D1. More exercises (#15, finding 3).** ◐ Built 2026-12-09 (N4), with the 48 exercises below; the list awaits the author's review before merging, since exercises can't be deleted in the app. A name already in the library is skipped, ignoring case, spaces and punctuation, so "push up" counts as Push-up. _Proposed:_
- 48 common exercises, so every coarse muscle has several. Each gets its equipment, movement and muscle contributions in the existing seed's style: 1.0 for the main mover, 0.3 to 0.5 for helpers. Contributions are a model, not a measurement (constitution §4).
- They go in through a one-time data migration that skips any name already in the library, so a built-in exercise you've renamed doesn't come back on the next deploy. The seed gets the same list for fresh databases.
- The full list, with contributions, comes for your review at the start of that milestone.

_The list, by main muscle: Q5's candidate names, unchanged. Barbell Deadlift moved from Back to Glutes, its main muscle._

**Chest**

| Exercise | Equipment | Movement | Type | Muscles |
|---|---|---|---|---|
| Dumbbell Bench Press | Dumbbell | horizontal push | compound | Chest 1.0 · Triceps 0.5 · Shoulders 0.3 |
| Incline Dumbbell Bench Press | Dumbbell | horizontal push | compound | Chest 1.0 · Shoulders 0.5 · Triceps 0.3 |
| Machine Chest Press | Machine | horizontal push | compound | Chest 1.0 · Triceps 0.5 · Shoulders 0.3 |
| Cable Fly | Cable Machine | other | isolation | Chest 1.0 |
| Pec Deck | Machine | other | isolation | Chest 1.0 |
| Push-up | Bodyweight | horizontal push | compound | Chest 1.0 · Triceps 0.5 · Shoulders 0.3 |
| Dip | Bodyweight | vertical push | compound | Chest 1.0 · Triceps 0.5 · Shoulders 0.3 |

**Back**

| Exercise | Equipment | Movement | Type | Muscles |
|---|---|---|---|---|
| Barbell Row | Barbell | horizontal pull | compound | Back 1.0 · Biceps 0.5 · Shoulders 0.3 |
| One-Arm Dumbbell Row | Dumbbell | horizontal pull | compound | Back 1.0 · Biceps 0.5 · Shoulders 0.3 |
| Seated Cable Row | Cable Machine | horizontal pull | compound | Back 1.0 · Biceps 0.5 · Shoulders 0.3 |
| Chest-Supported Machine Row | Machine | horizontal pull | compound | Back 1.0 · Biceps 0.5 · Shoulders 0.3 |
| Pull-up | Bodyweight | vertical pull | compound | Back 1.0 · Biceps 0.5 |
| Chin-up | Bodyweight | vertical pull | compound | Back 1.0 · Biceps 0.5 |
| Straight-Arm Cable Pulldown | Cable Machine | vertical pull | isolation | Back 1.0 |

**Shoulders**

| Exercise | Equipment | Movement | Type | Muscles |
|---|---|---|---|---|
| Barbell Overhead Press | Barbell | vertical push | compound | Shoulders 1.0 · Triceps 0.5 |
| Seated Dumbbell Shoulder Press | Dumbbell | vertical push | compound | Shoulders 1.0 · Triceps 0.5 |
| Machine Shoulder Press | Machine | vertical push | compound | Shoulders 1.0 · Triceps 0.5 |
| Dumbbell Lateral Raise | Dumbbell | other | isolation | Shoulders 1.0 |
| Reverse Pec Deck | Machine | other | isolation | Shoulders 1.0 · Back 0.3 |
| Face Pull | Cable Machine | horizontal pull | isolation | Shoulders 1.0 · Back 0.3 |

**Biceps**

| Exercise | Equipment | Movement | Type | Muscles |
|---|---|---|---|---|
| EZ-Bar Curl | Barbell | other | isolation | Biceps 1.0 |
| Hammer Curl | Dumbbell | other | isolation | Biceps 1.0 |
| Incline Dumbbell Curl | Dumbbell | other | isolation | Biceps 1.0 |
| Machine Preacher Curl | Machine | other | isolation | Biceps 1.0 |
| Cable Curl | Cable Machine | other | isolation | Biceps 1.0 |

**Triceps**

| Exercise | Equipment | Movement | Type | Muscles |
|---|---|---|---|---|
| Cable Triceps Pushdown | Cable Machine | other | isolation | Triceps 1.0 |
| EZ-Bar Skull Crusher | Barbell | other | isolation | Triceps 1.0 |
| Close-Grip Bench Press | Barbell | horizontal push | compound | Triceps 1.0 · Chest 0.5 · Shoulders 0.3 |
| Overhead Dumbbell Triceps Extension | Dumbbell | other | isolation | Triceps 1.0 |

**Quadriceps**

| Exercise | Equipment | Movement | Type | Muscles |
|---|---|---|---|---|
| Leg Press | Machine | squat knee dominant | compound | Quadriceps 1.0 · Glutes 0.5 |
| Hack Squat | Machine | squat knee dominant | compound | Quadriceps 1.0 · Glutes 0.5 |
| Leg Extension | Machine | other | isolation | Quadriceps 1.0 |
| Bulgarian Split Squat | Dumbbell | squat knee dominant | compound | Quadriceps 1.0 · Glutes 0.5 |
| Dumbbell Walking Lunge | Dumbbell | squat knee dominant | compound | Quadriceps 1.0 · Glutes 0.5 |
| Goblet Squat | Dumbbell | squat knee dominant | compound | Quadriceps 1.0 · Glutes 0.5 |

**Glutes**

| Exercise | Equipment | Movement | Type | Muscles |
|---|---|---|---|---|
| Barbell Deadlift | Barbell | squat hip dominant | compound | Glutes 1.0 · Hamstrings 0.5 · Back 0.5 · Quadriceps 0.3 |
| Barbell Hip Thrust | Barbell | hip extension | compound | Glutes 1.0 · Hamstrings 0.3 |
| Hip Abduction Machine | Machine | other | isolation | Glutes 1.0 |
| 45° Back Extension | Bodyweight | hip extension | compound | Glutes 1.0 · Hamstrings 0.5 · Back 0.3 |

**Hamstrings**

| Exercise | Equipment | Movement | Type | Muscles |
|---|---|---|---|---|
| Romanian Deadlift | Barbell | squat hip dominant | compound | Hamstrings 1.0 · Glutes 0.5 · Back 0.3 |
| Lying Leg Curl | Machine | knee flexion | isolation | Hamstrings 1.0 |
| Seated Leg Curl | Machine | knee flexion | isolation | Hamstrings 1.0 |

**Calves**

| Exercise | Equipment | Movement | Type | Muscles |
|---|---|---|---|---|
| Standing Calf Raise | Machine | other | isolation | Calves 1.0 |
| Seated Calf Raise | Machine | other | isolation | Calves 1.0 |

**Core**

| Exercise | Equipment | Movement | Type | Muscles |
|---|---|---|---|---|
| Cable Crunch | Cable Machine | other | isolation | Core 1.0 |
| Hanging Leg Raise | Bodyweight | other | isolation | Core 1.0 |
| Ab Wheel Rollout | Bodyweight | other | isolation | Core 1.0 |

**Warm-up**

| Exercise | Equipment | Movement | Type | Muscles |
|---|---|---|---|---|
| Band Pull-Apart | Band | other | warmup | Shoulders 1.0 · Back 0.3 |

_Notes for the review:_
- **The numbers:** 1.0 is the muscle the exercise is for, 0.5 a helper that does a big share of the work, and 0.3 a smaller share. They're the exercise editor's Primary, Secondary and Tertiary, so none shows as "Custom". They're a model, not a measurement (constitution §4): 0.5 follows the common "fractional sets" way of counting indirect work as half a set, and 0.3 is a heuristic.
- **Squats and lunges don't list Hamstrings:** in a study of squat depth (Kubo et al., 2019), the quadriceps and glutes grew and the hamstrings didn't. The built-in Barbell Back Squat still lists Hamstrings at 0.3, from the original examples; that's yours to change in the app.
- **Isolation exercises and the warm-up list one muscle,** unless a second clearly shares the work: the upper back in Reverse Pec Deck, Face Pull and Band Pull-Apart.
- **Equipment decides which Gym weights an exercise moves on.** The EZ-bar exercises use Barbell, since they take the same plates. If your Barbell weights start at the Olympic bar's 20 kg, start them at the EZ bar's weight instead, or the plan treats 20 kg as the lightest EZ-bar weight. The bodyweight exercises can be planned without a weight: the engine then copies the plan forward and leaves the reps to you. Added weight moves on your Bodyweight steps.
- **Movement** uses the existing list: "squat hip dominant" for the deadlifts, "hip extension" for the hip thrust and back extension, and "other" for exercises without a pattern of their own, such as curls and raises, as the original examples did. Leg Extension is "other", since the list has knee flexion but no knee extension.
- **Tibialis gets no exercise,** since none of the candidates trained it. Say if you want one, such as a Tibialis Raise.
- **Your dev database** has your own "Deadlift", so it would get Barbell Deadlift as well: the migration compares names, not exercises. It runs there the next time you run `uv run alembic upgrade head`.
- ⚠️ **The builder's checklist** for a new training day lists every exercise, so it grows from 8 rows to 56: 4,775 px at phone width, or 5.7 screens, because each row stacks the box, the name and the equipment. N4 leaves it as it is. Either of two small changes would fix it: one line per exercise, about half as long, or a muscle list above it, like Gym weights' "Set weights for…", showing one muscle's exercises at a time. Say if you want either before merging.

---

## 3. Questions for the author

- **Q1. Correcting a completed workout (A3).** Yes, for the active mesocycle, from the viewer, with the engine redoing its weeks (recommended)? Or only during a workout?
- **Q2. Home (C1).** Collapse the sections on Home (recommended), or move Drafts and History to their own pages?
- **Q3. Length (B5).** 1–52 with the 1-week rule (recommended), or 2–52, which needs no rule?
- **Q4. Mixed plans (B7).** One line per group (recommended: one function serves both screens), or leave it as it is?
- **Q5. Exercises (D1).** Which of these have you already added yourself, under any name? Anything to add or drop?
- **Q6. Gym weights (C2).** Does the hint wording match your gym?
- **Q7. Order (§4).** Workout page first (recommended), or planning first if your next block starts soon?

### Answers (2026-12-08)

The author answered all seven as recommended: corrections to completed workouts of the active mesocycle (Q1); collapsing on Home (Q2); 1–52 weeks with the 1-week rule (Q3); one line per group (Q4); the proposed Gym weights hints (Q6); the workout page first (Q7). For Q5 the author named no exercises of their own, so the full list is still reviewed at the start of N4, as planned.

---

## 4. Milestone plan

_Approved by the author, 2026-12-08. One milestone per session, each checked on a phone before the next starts._

| Status | # | Milestone | Contents |
|---|---|---|---|
| ☑ | N1 | Workout page | Built 2026-12-08 and checked on the author's phone after merging, the same day. A1, A2, A3; "+ Note" then moved onto the set's heading line at the author's request. |
| ☑ | N2 | Planning and wording | Built 2026-12-08 and checked on the author's phone after merging, 2026-12-09. B1–B7. The check asked for four changes, made before N3: set type and tempo on every planned set, the start refusal's wording, "− Note", and Delete draft at the left of every draft card. |
| ☑ | N3 | Home and Gym weights | Built 2026-12-09 and merged by the author the same day, who then started N4; no phone check was reported. C1, C2, C3. |
| ◐ | N4 | Exercise library | Built 2026-12-09 on `feature/n4-exercise-library`; the author's review of the list (D1) and phone check are still to do. D1. |
| ☐ | M6 | Block transitions | From the first round, unchanged: G2, G3, D-3 Restart. |
| ☐ | M5 | Offline | From the first round. Deferred by the author on 2026-12-08. |

**Why this order:** N1 comes first because it holds A3: today a mistyped set feeds the engine with no way to fix it. B1 and B2 are bugs, but each has a workaround: recreate the draft, and the message is clear apart from its id. If your current block ends before N2 is done, say so, and N2 and M6 move up.

⚠️ **M5 is deferred, not dropped.** Logging with no connection is a constitution principle (§3), so the plan keeps M5 at the end rather than removing it. Until it ships, logging needs a connection and waits through Render's cold start after 15 idle minutes. Each workout-page feature added before it, A3 most of all, is one more thing its queue will have to replay.

---

## Appendix: the author's list, verbatim

1. I don't like how "Notes" appear when logging a set in my phone, it seems to have a huge emphasis due to its huge size and placement compared to all the other logging components;
2. While drafting a mesocycle, in the prescriptions page I don't find it pleasant to have "All sets at once", it seems to be a good idea but in practice almost all exercise will have a mixed types, mixed tempos, mixed min reps, and mixed max reps. Auto filling from the previous set as you implemented is enough;
3. In the Prescriptions page from the Planning page while drafting a mesocycle, when filling the sets prescriptions on each exercise, there is a small title above the 3 boxes "Min reps", "Max reps", and "kg" and I think the two other boxes for set type and set tempo should also have a small title. By having a title, the values within the set tempo box should be "Normal", "Slow", "Explosive", and "Paused", instead of the current "normal tempo", "slow tempo", "explosive tempo", and "paused tempo";
4. I don't think there is an advantage to have hardcoded the minimum and maximum allowed weeks for the length of mesocycles. If having it hardcoded is easier, maybe setting it to be from 1 to 52 (that is equal to 1 year). I want to change the default mesocycle duration from 8 weeks to 4 weeks;
5. The options for Final week strategy are "Normal week", "Reduced load (deload)", "Rest (deload)", and "Strenght test" but I think there is no need to have the "(deload)" part in there, remove it;
6. When drafting a mesocycle, its description is something like this "4 weeks Final week: Rest (deload) Draft", it also has "(deload)", remove it. Another example is "4 weeks Final week: Normal week Draft" but I think there is no need to have the "week" part from "Normal week" in there, remove it. Both instances also appear in the View mesocycle page;
7. In the Plan section from the View mesocycle page, before pressing the exercise, i have the description "Week 4: 20 kg × 8 warm-up paused tempo, 40 kg × 5 warm-up paused tempo, 3 sets of 50 kg × 8–10 superset slow tempo" and i think this visual could be improved, when a prescription is simplier like "Week 4: 2 sets of 26 kg × 8–12 superset" the description is good but is not so pleasant when different sets are prescribed. I am not sure if I want to address this or let it be;
8. In the workout page, I would like to have the possibility to minimize the sets from exercises. For instance, if my workout have a lot of different exercises with a lot of sets and i want to see the exercises in that workout, I have to scroll a lot to see them so an option to minimize them would be nice;
9. In the Home menu I want to be able to minimize the mesocycles in "Draft" and in "History", minimize them or putting them in a different page;
10. I was testing a feature and, for that, i created a draft mesocycle but, by mistake, I created with 8 weeks. When I tried to change the length of that draft mesocycle I notice that I was not able to do it, so I needed to create a new one;
11. When I have a mesocycle active and I try to start a draft mesocycle, I get the expected error but the error message that is display for the user could be improved, having "(id=11)" does not help the user, maybe having the name of the active mesocycle would be better;
12. In the workout page while doing a workout, if I make a mistake logging a set, I want to be able to change it. I am still deciding if I want to let users make these changes to an already completed workout while making sure the progression engine catch the changes and adjusts the progression and the preview. Maybe yes to give them that opportunity, maybe it would be a quality life change;
13. In Gym weights page, I like the text, explaining the goal of this page, that you put below the title "Gym weights" but I don't like having the same text on every type of equipment, I rather have a longer text below the title like "The weights your gym has for each type of equipment, so the plan only suggests weights ypu have available to load.\nThe first tier's “From” is the lightest weight.\n“Every” is the jump in total weight.\nEach tier runs until the next one starts.". If there is a text on a type of equipment it should be specific to that type of equipment, for instance on Barbell could be "1.25 kg plates, a barbell goes up 2.5 kg, one plate on each side.";
14. In Gym weights page, visual improvements can be done, it is not pleasant to open this page and be greeted with a huge list of type of equipment users never used, maybe having a drop down menu to select the ones the user wants to change or view;
15. Improve the exercise list by adding more exercises;
