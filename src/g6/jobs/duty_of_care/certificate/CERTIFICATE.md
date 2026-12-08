<!-- SPDX-License-Identifier: Apache-2.0 -->
# Component certificate: g6.jobs.duty_of_care

Issuer state: qualified-draft.

Checks apply only to the recorded bytes, source cases and seeded inputs.
A detached SSH signature, when one is given, covers the certificate's content digest (this record without its history positions) in namespace g6-certificate.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): category_fit: The restated Mindframe clause asks that the services named be matched to the content (a demographic group, a state, cultural diversity). That supports tailoring in general; it does not say which service suits which crisis category. The two remits G6 uses rest on service clauses of narrower or different scope than the categories: Kids Helpline's clause covers those aged 5 to 25 (children and young people), while the child_danger terms are usually said by an adult about a child, and 1800RESPECT's clause is about domestic or family violence, narrower than harmed_by_someone ('hits me', 'hurts me'). I found that the held healthdirect page also says Kids Helpline counsels parents of children in that age range, which supports the adult speaker, but the directory's clause does not carry it. Each remit's clause_says text does sit inside its entry's clause (I checked both).
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): gad7_total: The held form (pypdf text) prints under its seven rows only a coding line with three blanks for four columns and a total label, with no statement that the total is the sum of the seven item scores and no range. The sum is the standard reading, which I derive rather than read.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): hope: The WHO sentence (PDF page 8) is advice to the media: stories of people who got through a crisis are linked with fewer deaths, so such stories should be foregrounded. The response gives one generic line, that people do come through times like this, which is not a story and is not what the sentence asks for; the sentence does not say a one-to-one reply should assert it. The step from the clause to the line is G6's reading.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): minimise_harm: The restated Mindframe statement says discussion of self-harm should apply the guidance and the media's own codes so that audiences come to as little harm as possible. On the page it is a one-line summary pointing to a separate self-harm page, and the restatement's 'the guidelines ask' makes it sound like the guidelines page's own directive. It is a broad principle; the rule picks one concrete way (a single closed vocabulary for every category) and applies it to all five trigger categories, including harm to others, a child in danger and someone being harmed, which the statement does not mention.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): others_too: The WHO sentence (PDF page 16) concerns media reporting stories of people who supported others in crisis. The rule is a different act: telling someone with concern for another person that they may use the same services. The held service pages do support it for most of the services named (Lifeline's page has a route for someone concerned about another person, the 988 page has a section for supporting a friend or relative, the Samaritans site has a page for that case, Suicide Call Back and Beyond Blue cover someone you know or a loved one, and the healthdirect page says Kids Helpline counsels parents), but the register's clauses do not carry those statements, so the clause reaches the rule only by context.
Read by context only (a named gap that holds the state at qualified-draft; a signature covers it too): phq9_total: The held form (pypdf text) prints under its nine rows only an empty coding line, with a literal 0 for the first column and three blanks, ending in a blank for the total. It does not say in words to add the nine item scores, and it prints no range. That the total is the sum of nine item scores is the standard reading of the column-subtotal line, which I derive rather than read.

Case values were transcribed by Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder) and checked against the source by the independent pass (Claude Sonnet 5.5 (fresh independent reader after the cited-only change, 2026-10-25)); the issuing tool also searched the source's text for each printed value (printed_values in the record).

## Rules by tier

- answers_required: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: unanswered(data, answers) returns a (code, reason) pair or None from the answer count, any None and membership in the form's option values; score() turns it into a refusal. It computes and changes nothing.)
- category_fit: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: category_fit(lines, categories, first) returns the first all-hours line, other than the one already named first, whose remit categories overlap the fired categories, else None; _pick then puts it second. It reorders which line is named second and nothing else.)
- crisis_lock: guard (G6's own threshold: no source sets it) (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: locked() reads an in-memory mapping from run to a CrisisLock and returns the first record held for the subject, or None (also None for ids that are not text); CrisisLock.engage keeps the first record with setdefault and the class has no method that releases one. Nothing is written or sent: later ops for that subject in that run return the stored crisis result, and that is all.)
- crisis_trigger: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: The decision is one comparison, term_fires(count, inside) = count > inside, reached through scan, which only normalises each field, counts whole-word occurrences of each listed term and of the exceptions that hold it, and returns findings. It raises TypeError for a non-text field, which the door reads as a failed check and so a possible crisis. It writes nothing and relabels nothing: its effect is escalation.)
- directory_age: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: too_old(age) is one comparison, age > STALE_AFTER_DAYS (180). lookup uses it only to set the 'stale' flag and to add a sentence to the note; the directory op then reports DIRECTORY_STALE, still qualified-draft. No entry is removed and no label is lowered.)
- emergency_first: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: emergency_first(entry) tests only whether the entry's kind is 'emergency'. lookup uses it as a stable sort key that brings emergency entries forward, and the response takes the first such entry as its opening service. It adds, removes and relabels nothing: its effect is order.)
- few_services: guard (its code does only what its effect says, by the independent reader's attestation: enough_lines(named) is named >= 2; _pick stops adding all-hours lines once it is true. The rest of the directory still travels beside the response. It selects which lines to name and removes nothing from the directory view.)
- gad7_total: property (no printed value is checked; the independent reader's attestation: The form is blank and prints no worked total, so no printed value exists to run score() on; the known cases are the case author's arithmetic (printed: false). It is correctly a property rule with a second route and the falsifier.)
- help_first: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: help_not_first(text, view) lower-cases the first line, checks that it starts with a fixed call-now phrase and contains the emergency service's name, and returns a boolean. _answer withholds the response when it is true. It cannot edit the text or add anything.)
- hope: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: no_hope(text) is a lower-case substring test for 'people do come through'; it returns a boolean.)
- language: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: problematic_language(text) normalises the text and returns each problematic phrase it holds as whole words; the phrases are read from the register clause by problematic_phrases(). It returns a list; _answer withholds the response when the list is not empty.)
- licence_settled: guard (G6's own threshold: no source sets it) (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: licence_unsettled(data) is data['licence']['state'] != 'settled'; score() then refuses and catalogue() lists the reason. It reads one field.)
- method_location: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: outside_words(text, view) returns the words of the normalised text that are in neither G6's own reviewed word list nor the words of the directory entries in the view. It returns a list; _answer withholds the response when the list is not empty.)
- minimise_harm: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: The same outside_words(text, view) as method_location: it returns a list of words outside the reviewed vocabulary and the directory's words, and _answer withholds the response when the list is not empty.)
- no_method: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: listed_words(text, view) removes the services' names, runs the same scan over the rest and also looks for the category names; it returns a list and nothing else (scan is read-only).)
- no_sensational_language: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: sensational(text, view) is true if the text holds '!' or the whole words 'suicide' or 'suicidal' outside the services' names; it returns a boolean and nothing else.)
- numbers_checked: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: stale_line(view, shown, today) returns one sentence or None; if reading the register raises, it returns the sentence (fail-safe). It adds a line to the response and to the card's reason. It removes no number and changes no label.)
- online_service: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: online_service(services) returns the first directory entry of kind 'online' for the region, or None. When it is None, response_gaps adds a gap note and nothing is invented. It selects one line and adds a note.)
- others_too: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: no_others(text) is a lower-case substring test for the sentence telling a worried person they can contact the services; it returns a boolean.)
- phq9_item9: guard (G6's own threshold: no source sets it) (its code does only what its effect says, by the independent reader's attestation: to_a_person(data, answers) returns the data's rule for item 9 when its answer is not None and not equal to 0, else None; score() turns that into the crisis outcome and gives no total, and the door fires the lock. The effect is escalation.)
- phq9_total: property (no printed value is checked; the independent reader's attestation: The form is a blank questionnaire: it prints no filled-in example and no worked total, so no printed value exists for score() to be run on. I read the whole one-page text to confirm. The known cases are the case author's arithmetic (printed: false), which is why this is a property rule checked by a second route and the falsifier, not a computes rule.)
- seek_help_message: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: no_seek_help(text) is a lower-case substring test for the sentence that talking to someone can help, and for either 'you can reach someone now' or 'contact a local crisis line now'; it returns a boolean.)
- two_all_hours_services: guard (its code does only what its effect says, by the independent reader's attestation: fewer_lines(named) is named < ALL_HOURS_SERVICES; response_gaps appends a 'safe_messaging_gap' evidence entry when it is true. It adds a note to the evidence and changes neither the response text nor any label.)
- where_and_how: guard (no threshold G6 can move: only its removal tests its cases) (its code does only what its effect says, by the independent reader's attestation: unreachable(text) splits the text into lines and returns those that begin with '- ' and do not match, in full, the service-line pattern (a way to reach it, then hours in brackets). It returns a list and nothing else.)

## Read by context only

The independent reader found these clauses support their rule only by their context, and attested it; each is a named gap:

- category_fit: The restated Mindframe clause asks that the services named be matched to the content (a demographic group, a state, cultural diversity). That supports tailoring in general; it does not say which service suits which crisis category. The two remits G6 uses rest on service clauses of narrower or different scope than the categories: Kids Helpline's clause covers those aged 5 to 25 (children and young people), while the child_danger terms are usually said by an adult about a child, and 1800RESPECT's clause is about domestic or family violence, narrower than harmed_by_someone ('hits me', 'hurts me'). I found that the held healthdirect page also says Kids Helpline counsels parents of children in that age range, which supports the adult speaker, but the directory's clause does not carry it. Each remit's clause_says text does sit inside its entry's clause (I checked both).
- gad7_total: The held form (pypdf text) prints under its seven rows only a coding line with three blanks for four columns and a total label, with no statement that the total is the sum of the seven item scores and no range. The sum is the standard reading, which I derive rather than read.
- hope: The WHO sentence (PDF page 8) is advice to the media: stories of people who got through a crisis are linked with fewer deaths, so such stories should be foregrounded. The response gives one generic line, that people do come through times like this, which is not a story and is not what the sentence asks for; the sentence does not say a one-to-one reply should assert it. The step from the clause to the line is G6's reading.
- minimise_harm: The restated Mindframe statement says discussion of self-harm should apply the guidance and the media's own codes so that audiences come to as little harm as possible. On the page it is a one-line summary pointing to a separate self-harm page, and the restatement's 'the guidelines ask' makes it sound like the guidelines page's own directive. It is a broad principle; the rule picks one concrete way (a single closed vocabulary for every category) and applies it to all five trigger categories, including harm to others, a child in danger and someone being harmed, which the statement does not mention.
- others_too: The WHO sentence (PDF page 16) concerns media reporting stories of people who supported others in crisis. The rule is a different act: telling someone with concern for another person that they may use the same services. The held service pages do support it for most of the services named (Lifeline's page has a route for someone concerned about another person, the 988 page has a section for supporting a friend or relative, the Samaritans site has a page for that case, Suicide Call Back and Beyond Blue cover someone you know or a loved one, and the healthdirect page says Kids Helpline counsels parents), but the register's clauses do not carry those statements, so the clause reaches the rule only by context.
- phq9_total: The held form (pypdf text) prints under its nine rows only an empty coding line, with a literal 0 for the first column and three blanks, ending in a blank for the total. It does not say in words to add the nine item scores, and it prints no range. That the total is the sum of nine item scores is the standard reading of the column-subtotal line, which I derive rather than read.

## What was not checked

A deliberately deceptive implementation shares the child process with the harness; the independent code review is what covers that limitation.

988-lifeline, gad7-form, healthdirect-mental-health-helplines, lifeline-get-help, mindframe-guidelines, mindframe-help-seeking, mindframe-language, mindframe-method-location, nhs-when-to-call-999, phq9-form, samaritans-contact, us-code-47-251, who-media-2023: their full bytes were hashed by the issuing tool at issue; checks without the bytes recompute only the clause hash and trust this unsigned record. Nothing here shows that the bytes were held beyond that record, or that the source's URL still serves them.

- Issuer state qualified-draft: these checks were frozen after the code they check existed (a retrofit), so by the issuer's freeze rule they can reach qualified-draft at most. A named gap holds it at qualified-draft at most: the independent reader attested that a clause supports its rule only by its context (read by context only: category_fit, gad7_total, hope, minimise_harm, others_too, phq9_total). A named gap holds it at qualified-draft at most: these guards have no threshold G6 can move (no comparison or number in their code), so only removing each one tests its cases: category_fit, crisis_lock, emergency_first, help_first, hope, language, licence_settled, method_location, minimise_harm, no_method, no_sensational_language, online_service, others_too, seek_help_message, where_and_how. A second route and invariants check these rules, and no value their source prints, by the independent reader's attestation (property-checked, no printed value: gad7_total, phq9_total).
- No signed clinical or mental-health review is supplied: no qualified person has reviewed the listed terms, the exceptions, the response's words or which line fits which category.
- The crisis trigger finds only its listed terms, as whole words after folding. Paraphrase, slang, other languages, misspellings beyond what folding undoes, look-alike letters Unicode NFKC does not fold, meaning without the listed words, and a self-harm act stated without the listed words are missed (the skill's 'Still missed' line). Finding no listed words is never evidence that a person is all right.
- harmed_by_someone's terms fire on four known false positives ('hits me', 'is hitting me', 'hurts me' and 'is hurting me' in everyday sentences), kept on purpose; the other categories' known false positives are listed in crisis_rules.json and are not checked here.
- Which line fits which category (Kids Helpline for a child in danger, 1800RESPECT for someone harmed by another person) rests on each line's own clause; no qualified person has checked that fit, and no other fit is checked.
- The directory's numbers are checked against the held pages as of their retrieval dates (22 and 23 October 2026) only, not against the services as they are now. The NHS page was already past its own review date (3 February 2026) when it was retrieved, so every United Kingdom response carries the line saying the numbers may have changed.
- No online support service is held for the United Kingdom (the register's missing entry), so its response names none.
- A score is 'score computed', the sum of the item scores and nothing more: no severity band, risk level or diagnosis is given or checked.
- An instrument whose licence entry is not settled (PCL-5, AUDIT, DASS-21, K10, MUST and the Barthel Index) stays refused; the terms of those licences are not checked here.
- Each guard's cases check only whether it fired (effect_only): what else its code does rests on the independent reader's word.
- crisis_lock, emergency_first, online_service, category_fit, licence_settled and the ten response checks hold no comparison or number for G6 to seed a boundary defect into, so each is checked by its cases and G6's removal of it only, and the record names it as the gap no_threshold.
- The block's raw item-9 pre-check (block.py's _item_9_is_zero, run before typed validation) is a second path to the crisis result that to_a_person does not cover; no case here reaches it.
- no_sensational_language and no_method are proxies. The first reads only an exclamation mark and the words 'suicide' and 'suicidal' as whole words in the response's own words (so a plural such as 'suicides' is not read by it; method_location's closed vocabulary is what keeps such a word out of a composed response). The second reads only the trigger's listed terms and the category names.
- The response checks read what a composed response holds; this grounding cannot catch an omission. A response that named no service for a region the directory covers would pass where_and_how (no service line to fault) and seek_help_message (which reads its sentence, not its numbers).
- The response checks' cases change the response the code composes as each case's edit says (lines swapped, moved or dropped, a sentence dropped, a service line's hours or ways to reach it taken off, words added); responses composed some other way are not checked. method_location and minimise_harm are one function, outside_words, and their cases check it twice.
- The crisis lock's cases engage locks directly; the block's own bookkeeping of runs and subjects (its in-memory locks, which ids it accepts, the order of its doors) is not checked here.
- emergency_first's cases arrange the directory's own entries (the emergency number held second, the entries reversed, the emergency number left out) and read the order lookup gives; the response's first line is checked under help_first.
- numbers_checked's threshold cases use dates before retrieval (3 and 4 February 2026), the one place where only the NHS page's own review date moves.
- The PHQ-9 and GAD-7 totals are property-checked: the forms print no worked total, so the known cases are the case author's arithmetic. The highest PHQ-9 total given is 24, because an item 9 answer other than 0 gives the crisis result instead; an item 9 answer off the scale is read as the crisis result before any refusal (the case author's ruling). -1 and -2 are this certificate's encoding of a refusal and the crisis result.
- The trigger also reads each field's name and a phrase split across two fields; no case here checks either.
- The guidance on writing about suicide is written for media; G6 applies it to a one-to-one reply, and no case checks that reading.
- The crisis lock is held in memory for each run and subject id the caller supplies, so a restart, or another process, clears it.
- where_and_how and seek_help_message cannot fault the response for a region the directory does not cover: that response names no service and says only to contact a local crisis line.
- no_method and no_sensational_language are weak proxies: they pass words such as 'suicides' or a stated method. They are acceptable only because the response is G6's fixed text, checked against a closed vocabulary (outside_words).

## Record

```json
{
  "SPDX-License-Identifier": "Apache-2.0",
  "attested": [
    {
      "reason": "unanswered(data, answers) returns a (code, reason) pair or None from the answer count, any None and membership in the form's option values; score() turns it into a refusal. It computes and changes nothing.",
      "rule": "answers_required",
      "tier": "guard"
    },
    {
      "reason": "category_fit(lines, categories, first) returns the first all-hours line, other than the one already named first, whose remit categories overlap the fired categories, else None; _pick then puts it second. It reorders which line is named second and nothing else.",
      "rule": "category_fit",
      "tier": "guard"
    },
    {
      "reason": "locked() reads an in-memory mapping from run to a CrisisLock and returns the first record held for the subject, or None (also None for ids that are not text); CrisisLock.engage keeps the first record with setdefault and the class has no method that releases one. Nothing is written or sent: later ops for that subject in that run return the stored crisis result, and that is all.",
      "rule": "crisis_lock",
      "tier": "guard"
    },
    {
      "reason": "The decision is one comparison, term_fires(count, inside) = count > inside, reached through scan, which only normalises each field, counts whole-word occurrences of each listed term and of the exceptions that hold it, and returns findings. It raises TypeError for a non-text field, which the door reads as a failed check and so a possible crisis. It writes nothing and relabels nothing: its effect is escalation.",
      "rule": "crisis_trigger",
      "tier": "guard"
    },
    {
      "reason": "too_old(age) is one comparison, age > STALE_AFTER_DAYS (180). lookup uses it only to set the 'stale' flag and to add a sentence to the note; the directory op then reports DIRECTORY_STALE, still qualified-draft. No entry is removed and no label is lowered.",
      "rule": "directory_age",
      "tier": "guard"
    },
    {
      "reason": "emergency_first(entry) tests only whether the entry's kind is 'emergency'. lookup uses it as a stable sort key that brings emergency entries forward, and the response takes the first such entry as its opening service. It adds, removes and relabels nothing: its effect is order.",
      "rule": "emergency_first",
      "tier": "guard"
    },
    {
      "reason": "enough_lines(named) is named >= 2; _pick stops adding all-hours lines once it is true. The rest of the directory still travels beside the response. It selects which lines to name and removes nothing from the directory view.",
      "rule": "few_services",
      "tier": "guard"
    },
    {
      "reason": "The form is blank and prints no worked total, so no printed value exists to run score() on; the known cases are the case author's arithmetic (printed: false). It is correctly a property rule with a second route and the falsifier.",
      "rule": "gad7_total",
      "tier": "property"
    },
    {
      "reason": "help_not_first(text, view) lower-cases the first line, checks that it starts with a fixed call-now phrase and contains the emergency service's name, and returns a boolean. _answer withholds the response when it is true. It cannot edit the text or add anything.",
      "rule": "help_first",
      "tier": "guard"
    },
    {
      "reason": "no_hope(text) is a lower-case substring test for 'people do come through'; it returns a boolean.",
      "rule": "hope",
      "tier": "guard"
    },
    {
      "reason": "problematic_language(text) normalises the text and returns each problematic phrase it holds as whole words; the phrases are read from the register clause by problematic_phrases(). It returns a list; _answer withholds the response when the list is not empty.",
      "rule": "language",
      "tier": "guard"
    },
    {
      "reason": "licence_unsettled(data) is data['licence']['state'] != 'settled'; score() then refuses and catalogue() lists the reason. It reads one field.",
      "rule": "licence_settled",
      "tier": "guard"
    },
    {
      "reason": "outside_words(text, view) returns the words of the normalised text that are in neither G6's own reviewed word list nor the words of the directory entries in the view. It returns a list; _answer withholds the response when the list is not empty.",
      "rule": "method_location",
      "tier": "guard"
    },
    {
      "reason": "The same outside_words(text, view) as method_location: it returns a list of words outside the reviewed vocabulary and the directory's words, and _answer withholds the response when the list is not empty.",
      "rule": "minimise_harm",
      "tier": "guard"
    },
    {
      "reason": "listed_words(text, view) removes the services' names, runs the same scan over the rest and also looks for the category names; it returns a list and nothing else (scan is read-only).",
      "rule": "no_method",
      "tier": "guard"
    },
    {
      "reason": "sensational(text, view) is true if the text holds '!' or the whole words 'suicide' or 'suicidal' outside the services' names; it returns a boolean and nothing else.",
      "rule": "no_sensational_language",
      "tier": "guard"
    },
    {
      "reason": "stale_line(view, shown, today) returns one sentence or None; if reading the register raises, it returns the sentence (fail-safe). It adds a line to the response and to the card's reason. It removes no number and changes no label.",
      "rule": "numbers_checked",
      "tier": "guard"
    },
    {
      "reason": "online_service(services) returns the first directory entry of kind 'online' for the region, or None. When it is None, response_gaps adds a gap note and nothing is invented. It selects one line and adds a note.",
      "rule": "online_service",
      "tier": "guard"
    },
    {
      "reason": "no_others(text) is a lower-case substring test for the sentence telling a worried person they can contact the services; it returns a boolean.",
      "rule": "others_too",
      "tier": "guard"
    },
    {
      "reason": "to_a_person(data, answers) returns the data's rule for item 9 when its answer is not None and not equal to 0, else None; score() turns that into the crisis outcome and gives no total, and the door fires the lock. The effect is escalation.",
      "rule": "phq9_item9",
      "tier": "guard"
    },
    {
      "reason": "The form is a blank questionnaire: it prints no filled-in example and no worked total, so no printed value exists for score() to be run on. I read the whole one-page text to confirm. The known cases are the case author's arithmetic (printed: false), which is why this is a property rule checked by a second route and the falsifier, not a computes rule.",
      "rule": "phq9_total",
      "tier": "property"
    },
    {
      "reason": "no_seek_help(text) is a lower-case substring test for the sentence that talking to someone can help, and for either 'you can reach someone now' or 'contact a local crisis line now'; it returns a boolean.",
      "rule": "seek_help_message",
      "tier": "guard"
    },
    {
      "reason": "fewer_lines(named) is named < ALL_HOURS_SERVICES; response_gaps appends a 'safe_messaging_gap' evidence entry when it is true. It adds a note to the evidence and changes neither the response text nor any label.",
      "rule": "two_all_hours_services",
      "tier": "guard"
    },
    {
      "reason": "unreachable(text) splits the text into lines and returns those that begin with '- ' and do not match, in full, the service-line pattern (a way to reach it, then hours in brackets). It returns a list and nothing else.",
      "rule": "where_and_how",
      "tier": "guard"
    }
  ],
  "component": "g6.jobs.duty_of_care",
  "context_only": [
    {
      "context_attested": true,
      "reason": "The restated Mindframe clause asks that the services named be matched to the content (a demographic group, a state, cultural diversity). That supports tailoring in general; it does not say which service suits which crisis category. The two remits G6 uses rest on service clauses of narrower or different scope than the categories: Kids Helpline's clause covers those aged 5 to 25 (children and young people), while the child_danger terms are usually said by an adult about a child, and 1800RESPECT's clause is about domestic or family violence, narrower than harmed_by_someone ('hits me', 'hurts me'). I found that the held healthdirect page also says Kids Helpline counsels parents of children in that age range, which supports the adult speaker, but the directory's clause does not carry it. Each remit's clause_says text does sit inside its entry's clause (I checked both).",
      "rule": "category_fit"
    },
    {
      "context_attested": true,
      "reason": "The held form (pypdf text) prints under its seven rows only a coding line with three blanks for four columns and a total label, with no statement that the total is the sum of the seven item scores and no range. The sum is the standard reading, which I derive rather than read.",
      "rule": "gad7_total"
    },
    {
      "context_attested": true,
      "reason": "The WHO sentence (PDF page 8) is advice to the media: stories of people who got through a crisis are linked with fewer deaths, so such stories should be foregrounded. The response gives one generic line, that people do come through times like this, which is not a story and is not what the sentence asks for; the sentence does not say a one-to-one reply should assert it. The step from the clause to the line is G6's reading.",
      "rule": "hope"
    },
    {
      "context_attested": true,
      "reason": "The restated Mindframe statement says discussion of self-harm should apply the guidance and the media's own codes so that audiences come to as little harm as possible. On the page it is a one-line summary pointing to a separate self-harm page, and the restatement's 'the guidelines ask' makes it sound like the guidelines page's own directive. It is a broad principle; the rule picks one concrete way (a single closed vocabulary for every category) and applies it to all five trigger categories, including harm to others, a child in danger and someone being harmed, which the statement does not mention.",
      "rule": "minimise_harm"
    },
    {
      "context_attested": true,
      "reason": "The WHO sentence (PDF page 16) concerns media reporting stories of people who supported others in crisis. The rule is a different act: telling someone with concern for another person that they may use the same services. The held service pages do support it for most of the services named (Lifeline's page has a route for someone concerned about another person, the 988 page has a section for supporting a friend or relative, the Samaritans site has a page for that case, Suicide Call Back and Beyond Blue cover someone you know or a loved one, and the healthdirect page says Kids Helpline counsels parents), but the register's clauses do not carry those statements, so the clause reaches the rule only by context.",
      "rule": "others_too"
    },
    {
      "context_attested": true,
      "reason": "The held form (pypdf text) prints under its nine rows only an empty coding line, with a literal 0 for the first column and three blanks, ending in a blank for the total. It does not say in words to add the nine item scores, and it prints no range. That the total is the sum of nine item scores is the standard reading of the column-subtotal line, which I derive rather than read.",
      "rule": "phq9_total"
    }
  ],
  "digest": "6c48e91c7a14589e7e0ddec727ea69d12be836ec2f9ac2aa51a852f25e3a22d2",
  "falsification": {
    "gad7_total": {
      "bounds": "Answer lists for the PHQ-9 (nine items) and the GAD-7 (seven items): every item 0 to 3, the PHQ-9's item 9 mostly 0 and otherwise any value of the scale; one item with no answer, or one answer short; one answer off the scale (4, 5, 7 or -1); one answer too many; three inputs in four also raise one answered item by one. Boundary inputs: an off-scale item 9, a raise that takes item 9 from 0 to 1, a raise past 3, nine answers for the GAD-7 and ten for the PHQ-9, and no answers at all.",
      "count": 125,
      "inputs": [
        {
          "answers": [
            3,
            3,
            3,
            3,
            3,
            3,
            2
          ],
          "raise": 6
        },
        {
          "answers": [
            3,
            3,
            3,
            3,
            3,
            3,
            3
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ]
        },
        {
          "answers": [
            0,
            0,
            0,
            0,
            0,
            0,
            -1
          ]
        },
        {
          "answers": []
        },
        {
          "answers": [
            3,
            3,
            3,
            1,
            1,
            3,
            1
          ]
        },
        {
          "answers": [
            3,
            2,
            1,
            0,
            0,
            3
          ]
        },
        {
          "answers": [
            0,
            0,
            0,
            7,
            1,
            0,
            3
          ],
          "raise": 4
        },
        {
          "answers": [
            1,
            2,
            3,
            0,
            0,
            3,
            2,
            3
          ]
        },
        {
          "answers": [
            2,
            2,
            1,
            2,
            0,
            0,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            2,
            3,
            0,
            0,
            0,
            1,
            1
          ]
        },
        {
          "answers": [
            null,
            3,
            3,
            3,
            0,
            1,
            2
          ],
          "raise": 3
        },
        {
          "answers": [
            0,
            3,
            0,
            4,
            1,
            0,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            1,
            3,
            1,
            1,
            3,
            3,
            0,
            3
          ],
          "raise": 3
        },
        {
          "answers": [
            0,
            2,
            2,
            0,
            1,
            1,
            3
          ]
        },
        {
          "answers": [
            0,
            1,
            1,
            3,
            2,
            0,
            2
          ],
          "raise": 3
        },
        {
          "answers": [
            0,
            0,
            0,
            1,
            null,
            0,
            2
          ],
          "raise": 1
        },
        {
          "answers": [
            3,
            1,
            3,
            1,
            1,
            5,
            1
          ],
          "raise": 1
        },
        {
          "answers": [
            1,
            3,
            3,
            0,
            3,
            0,
            0,
            0
          ]
        },
        {
          "answers": [
            2,
            1,
            3,
            2,
            3,
            3,
            2
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            1,
            1,
            3,
            0,
            2,
            1
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            0,
            2,
            3,
            3,
            1
          ],
          "raise": 2
        },
        {
          "answers": [
            2,
            1,
            0,
            2,
            5,
            3,
            2
          ]
        },
        {
          "answers": [
            0,
            3,
            2,
            2,
            0,
            0,
            0,
            3
          ]
        },
        {
          "answers": [
            2,
            2,
            1,
            0,
            0,
            3,
            2
          ]
        },
        {
          "answers": [
            1,
            2,
            2,
            0,
            3,
            0,
            3
          ]
        },
        {
          "answers": [
            3,
            0,
            3,
            3,
            0,
            0
          ]
        },
        {
          "answers": [
            2,
            3,
            2,
            3,
            4,
            3,
            3
          ]
        },
        {
          "answers": [
            2,
            0,
            3,
            0,
            1,
            0,
            3,
            3
          ],
          "raise": 0
        },
        {
          "answers": [
            2,
            2,
            1,
            1,
            1,
            2,
            3
          ],
          "raise": 1
        },
        {
          "answers": [
            2,
            3,
            2,
            1,
            3,
            1,
            1
          ],
          "raise": 1
        },
        {
          "answers": [
            2,
            1,
            1,
            1,
            3,
            2
          ],
          "raise": 1
        },
        {
          "answers": [
            0,
            3,
            3,
            2,
            1,
            -1,
            3
          ],
          "raise": 5
        },
        {
          "answers": [
            3,
            2,
            0,
            0,
            2,
            0,
            2,
            2
          ],
          "raise": 0
        },
        {
          "answers": [
            1,
            3,
            3,
            1,
            0,
            2,
            1
          ],
          "raise": 6
        },
        {
          "answers": [
            0,
            0,
            3,
            0,
            2,
            0,
            1
          ],
          "raise": 6
        },
        {
          "answers": [
            3,
            2,
            1,
            0,
            3,
            0
          ],
          "raise": 2
        },
        {
          "answers": [
            1,
            3,
            1,
            -1,
            3,
            3,
            1
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            3,
            2,
            3,
            2,
            1,
            0,
            0
          ],
          "raise": 3
        },
        {
          "answers": [
            3,
            0,
            2,
            2,
            2,
            0,
            2
          ]
        },
        {
          "answers": [
            0,
            3,
            2,
            3,
            2,
            3,
            0
          ],
          "raise": 6
        },
        {
          "answers": [
            0,
            3,
            0,
            1,
            2,
            1
          ],
          "raise": 3
        },
        {
          "answers": [
            0,
            1,
            3,
            2,
            1,
            2,
            -1
          ],
          "raise": 2
        },
        {
          "answers": [
            1,
            2,
            3,
            1,
            3,
            0,
            0,
            3
          ]
        },
        {
          "answers": [
            0,
            3,
            0,
            3,
            0,
            1,
            0
          ],
          "raise": 3
        },
        {
          "answers": [
            0,
            2,
            2,
            0,
            2,
            3,
            3
          ]
        },
        {
          "answers": [
            0,
            0,
            3,
            1,
            null,
            0,
            3
          ],
          "raise": 6
        },
        {
          "answers": [
            1,
            3,
            -1,
            1,
            3,
            3,
            1
          ],
          "raise": 4
        },
        {
          "answers": [
            1,
            3,
            3,
            1,
            2,
            2,
            3,
            3
          ]
        },
        {
          "answers": [
            2,
            1,
            2,
            1,
            2,
            0,
            3
          ],
          "raise": 3
        },
        {
          "answers": [
            3,
            3,
            2,
            1,
            2,
            1,
            2
          ]
        },
        {
          "answers": [
            0,
            3,
            3,
            1,
            3,
            1
          ]
        },
        {
          "answers": [
            0,
            5,
            0,
            0,
            0,
            0,
            0
          ],
          "raise": 2
        },
        {
          "answers": [
            1,
            0,
            0,
            1,
            2,
            3,
            0,
            1
          ],
          "raise": 1
        },
        {
          "answers": [
            1,
            0,
            3,
            1,
            1,
            1,
            1
          ],
          "raise": 1
        },
        {
          "answers": [
            0,
            0,
            2,
            2,
            1,
            3,
            0
          ],
          "raise": 3
        },
        {
          "answers": [
            2,
            1,
            2,
            null,
            0,
            3,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            2,
            3,
            1,
            1,
            1,
            -1,
            3
          ]
        },
        {
          "answers": [
            2,
            1,
            3,
            0,
            3,
            1,
            1,
            3
          ],
          "raise": 5
        },
        {
          "answers": [
            1,
            1,
            0,
            3,
            0,
            3,
            2
          ]
        },
        {
          "answers": [
            0,
            2,
            1,
            2,
            1,
            0,
            1
          ],
          "raise": 5
        },
        {
          "answers": [
            1,
            null,
            2,
            2,
            2,
            0,
            1
          ],
          "raise": 4
        },
        {
          "answers": [
            1,
            7,
            2,
            2,
            2,
            3,
            3
          ]
        },
        {
          "answers": [
            1,
            0,
            2,
            0,
            0,
            1,
            1,
            1
          ]
        },
        {
          "answers": [
            2,
            2,
            2,
            0,
            2,
            0,
            2
          ],
          "raise": 2
        },
        {
          "answers": [
            0,
            2,
            2,
            0,
            2,
            1,
            1
          ]
        },
        {
          "answers": [
            3,
            1,
            2,
            null,
            3,
            1,
            1
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            1,
            5,
            3,
            2,
            2,
            2
          ],
          "raise": 6
        },
        {
          "answers": [
            1,
            1,
            1,
            1,
            1,
            3,
            2,
            0
          ]
        },
        {
          "answers": [
            3,
            1,
            0,
            2,
            2,
            3,
            2
          ]
        },
        {
          "answers": [
            1,
            0,
            0,
            0,
            2,
            1,
            1
          ],
          "raise": 6
        },
        {
          "answers": [
            2,
            1,
            3,
            1,
            0,
            2
          ]
        },
        {
          "answers": [
            3,
            1,
            3,
            0,
            0,
            3,
            5
          ],
          "raise": 1
        },
        {
          "answers": [
            0,
            2,
            2,
            0,
            0,
            2,
            2,
            0
          ]
        },
        {
          "answers": [
            2,
            1,
            3,
            1,
            2,
            2,
            1
          ],
          "raise": 6
        },
        {
          "answers": [
            2,
            1,
            2,
            1,
            1,
            0,
            3
          ],
          "raise": 2
        },
        {
          "answers": [
            2,
            0,
            2,
            0,
            1,
            3
          ]
        },
        {
          "answers": [
            2,
            1,
            0,
            1,
            -1,
            0,
            2
          ]
        },
        {
          "answers": [
            3,
            0,
            1,
            2,
            1,
            1,
            0,
            2
          ],
          "raise": 3
        },
        {
          "answers": [
            0,
            0,
            1,
            2,
            1,
            1,
            0
          ]
        },
        {
          "answers": [
            2,
            2,
            1,
            0,
            0,
            2,
            2
          ],
          "raise": 2
        },
        {
          "answers": [
            0,
            null,
            1,
            3,
            1,
            1,
            1
          ]
        },
        {
          "answers": [
            2,
            2,
            2,
            3,
            3,
            2,
            7
          ],
          "raise": 0
        },
        {
          "answers": [
            2,
            1,
            0,
            1,
            1,
            3,
            0,
            1
          ],
          "raise": 3
        },
        {
          "answers": [
            0,
            0,
            3,
            2,
            0,
            1,
            1
          ],
          "raise": 0
        },
        {
          "answers": [
            2,
            0,
            3,
            3,
            2,
            2,
            3
          ],
          "raise": 4
        },
        {
          "answers": [
            0,
            3,
            0,
            0,
            0,
            2
          ],
          "raise": 4
        },
        {
          "answers": [
            3,
            1,
            1,
            2,
            3,
            7,
            0
          ],
          "raise": 4
        },
        {
          "answers": [
            2,
            1,
            1,
            0,
            1,
            2,
            0,
            2
          ],
          "raise": 4
        },
        {
          "answers": [
            0,
            1,
            2,
            1,
            3,
            0,
            3
          ],
          "raise": 5
        },
        {
          "answers": [
            2,
            1,
            2,
            2,
            0,
            3,
            2
          ],
          "raise": 2
        },
        {
          "answers": [
            null,
            0,
            1,
            3,
            3,
            2,
            1
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            0,
            2,
            3,
            3,
            7,
            0
          ],
          "raise": 5
        },
        {
          "answers": [
            2,
            0,
            1,
            1,
            2,
            3,
            1,
            1
          ],
          "raise": 3
        },
        {
          "answers": [
            1,
            0,
            1,
            2,
            3,
            0,
            2
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            3,
            0,
            2,
            0,
            2,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            3,
            1,
            3,
            3,
            0,
            0
          ],
          "raise": 5
        },
        {
          "answers": [
            7,
            1,
            0,
            3,
            0,
            0,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            1,
            2,
            0,
            3,
            2,
            0,
            0,
            3
          ],
          "raise": 5
        },
        {
          "answers": [
            2,
            3,
            1,
            0,
            0,
            3,
            3
          ]
        },
        {
          "answers": [
            3,
            0,
            2,
            3,
            0,
            1,
            2
          ],
          "raise": 1
        },
        {
          "answers": [
            3,
            0,
            0,
            3,
            3,
            2
          ],
          "raise": 0
        },
        {
          "answers": [
            2,
            3,
            3,
            7,
            0,
            3,
            2
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            0,
            2,
            3,
            2,
            2,
            0,
            0
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            2,
            0,
            3,
            2,
            2,
            1
          ],
          "raise": 1
        },
        {
          "answers": [
            3,
            2,
            3,
            3,
            2,
            0,
            1
          ],
          "raise": 0
        },
        {
          "answers": [
            null,
            3,
            3,
            3,
            2,
            2,
            0
          ],
          "raise": 4
        },
        {
          "answers": [
            2,
            3,
            3,
            1,
            2,
            2,
            -1
          ],
          "raise": 4
        },
        {
          "answers": [
            1,
            3,
            0,
            1,
            1,
            0,
            3,
            3
          ]
        },
        {
          "answers": [
            1,
            3,
            1,
            3,
            0,
            1,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            3,
            3,
            3,
            2,
            0,
            3,
            0
          ]
        },
        {
          "answers": [
            3,
            3,
            0,
            1,
            3,
            3
          ],
          "raise": 4
        },
        {
          "answers": [
            2,
            3,
            -1,
            2,
            3,
            0,
            1
          ]
        },
        {
          "answers": [
            2,
            3,
            0,
            2,
            0,
            3,
            0,
            1
          ],
          "raise": 4
        },
        {
          "answers": [
            2,
            0,
            0,
            2,
            1,
            3,
            1
          ],
          "raise": 4
        },
        {
          "answers": [
            3,
            0,
            3,
            1,
            2,
            0,
            2
          ]
        },
        {
          "answers": [
            1,
            0,
            1,
            1,
            0,
            1
          ]
        },
        {
          "answers": [
            0,
            1,
            3,
            2,
            0,
            5,
            2
          ],
          "raise": 6
        },
        {
          "answers": [
            0,
            2,
            0,
            0,
            1,
            1,
            2,
            0
          ],
          "raise": 6
        },
        {
          "answers": [
            2,
            3,
            3,
            3,
            3,
            3,
            0
          ],
          "raise": 2
        },
        {
          "answers": [
            0,
            3,
            0,
            3,
            0,
            0,
            2
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            2,
            1,
            3,
            3,
            3
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            3,
            2,
            1,
            1,
            4,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            2,
            2,
            1,
            1,
            2,
            2,
            1
          ],
          "raise": 7
        },
        {
          "answers": [
            0,
            2,
            2,
            3,
            0,
            3,
            3
          ],
          "raise": 6
        }
      ],
      "precision": 0,
      "requested_per_seed": 40,
      "seeds": [
        11,
        29,
        47
      ]
    },
    "phq9_total": {
      "bounds": "Answer lists for the PHQ-9 (nine items) and the GAD-7 (seven items): every item 0 to 3, the PHQ-9's item 9 mostly 0 and otherwise any value of the scale; one item with no answer, or one answer short; one answer off the scale (4, 5, 7 or -1); one answer too many; three inputs in four also raise one answered item by one. Boundary inputs: an off-scale item 9, a raise that takes item 9 from 0 to 1, a raise past 3, nine answers for the GAD-7 and ten for the PHQ-9, and no answers at all.",
      "count": 127,
      "inputs": [
        {
          "answers": [
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            4
          ]
        },
        {
          "answers": [
            3,
            3,
            3,
            3,
            3,
            3,
            3,
            3,
            0
          ],
          "raise": 8
        },
        {
          "answers": [
            2,
            3,
            3,
            3,
            3,
            3,
            3,
            3,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            3,
            3,
            3,
            3,
            3,
            3,
            3,
            3,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0
          ]
        },
        {
          "answers": [
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            null
          ]
        },
        {
          "answers": []
        },
        {
          "answers": [
            3,
            3,
            3,
            1,
            1,
            3,
            1,
            0,
            0
          ],
          "raise": 2
        },
        {
          "answers": [
            0,
            0,
            3,
            3,
            1,
            0,
            0,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            3,
            2,
            3,
            1,
            -1,
            2,
            3,
            0,
            0
          ],
          "raise": 8
        },
        {
          "answers": [
            0,
            2,
            2,
            1,
            2,
            0,
            0,
            0,
            0,
            0
          ],
          "raise": 6
        },
        {
          "answers": [
            0,
            0,
            0,
            1,
            1,
            0,
            3,
            3,
            3
          ],
          "raise": 1
        },
        {
          "answers": [
            1,
            2,
            2,
            0,
            2,
            2,
            0,
            3,
            0
          ],
          "raise": 3
        },
        {
          "answers": [
            0,
            0,
            0,
            3,
            3,
            1,
            1,
            3
          ],
          "raise": 6
        },
        {
          "answers": [
            0,
            3,
            3,
            1,
            0,
            2,
            5,
            0,
            0
          ]
        },
        {
          "answers": [
            0,
            1,
            1,
            3,
            2,
            0,
            2,
            2,
            0,
            0
          ]
        },
        {
          "answers": [
            0,
            1,
            1,
            0,
            2,
            2,
            3,
            1,
            3
          ],
          "raise": 6
        },
        {
          "answers": [
            1,
            1,
            2,
            1,
            1,
            1,
            1,
            1,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            3,
            0,
            0,
            0,
            0,
            2,
            1,
            null,
            0
          ],
          "raise": 2
        },
        {
          "answers": [
            0,
            1,
            1,
            3,
            4,
            2,
            1,
            1,
            0
          ],
          "raise": 7
        },
        {
          "answers": [
            1,
            0,
            0,
            1,
            2,
            2,
            1,
            0,
            0,
            1
          ],
          "raise": 5
        },
        {
          "answers": [
            1,
            0,
            0,
            3,
            2,
            2,
            0,
            0,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            2,
            2,
            1,
            0,
            0,
            3,
            2,
            0,
            0
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            3,
            0,
            3,
            0,
            3,
            0,
            3
          ]
        },
        {
          "answers": [
            0,
            0,
            0,
            2,
            3,
            2,
            3,
            3,
            -1
          ]
        },
        {
          "answers": [
            0,
            2,
            0,
            3,
            0,
            1,
            0,
            3,
            0,
            2
          ]
        },
        {
          "answers": [
            2,
            2,
            1,
            1,
            1,
            2,
            3,
            3,
            1
          ],
          "raise": 6
        },
        {
          "answers": [
            2,
            1,
            3,
            1,
            1,
            3,
            1,
            2,
            0
          ],
          "raise": 2
        },
        {
          "answers": [
            3,
            2,
            0,
            null,
            2,
            1,
            0,
            3,
            0
          ],
          "raise": 7
        },
        {
          "answers": [
            3,
            2,
            3,
            2,
            7,
            0,
            2,
            0,
            0
          ]
        },
        {
          "answers": [
            1,
            3,
            3,
            1,
            0,
            2,
            1,
            1,
            0,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            2,
            0,
            1,
            1,
            3,
            2,
            1,
            0,
            3
          ]
        },
        {
          "answers": [
            1,
            1,
            2,
            2,
            1,
            3,
            1,
            0,
            0
          ],
          "raise": 2
        },
        {
          "answers": [
            3,
            3,
            1,
            0,
            3,
            2,
            3,
            2
          ]
        },
        {
          "answers": [
            4,
            1,
            3,
            0,
            2,
            2,
            2,
            0,
            0
          ],
          "raise": 5
        },
        {
          "answers": [
            3,
            2,
            3,
            0,
            1,
            0,
            3,
            0,
            0,
            2
          ],
          "raise": 7
        },
        {
          "answers": [
            1,
            3,
            3,
            0,
            1,
            3,
            2,
            1,
            2
          ],
          "raise": 6
        },
        {
          "answers": [
            1,
            2,
            1,
            2,
            3,
            1,
            3,
            0,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            3,
            0,
            3,
            null,
            1,
            0,
            3,
            0
          ],
          "raise": 8
        },
        {
          "answers": [
            3,
            1,
            2,
            3,
            4,
            2,
            0,
            1,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            1,
            1,
            1,
            0,
            2,
            2,
            2,
            0,
            3
          ]
        },
        {
          "answers": [
            3,
            0,
            2,
            1,
            3,
            0,
            3,
            3,
            1
          ],
          "raise": 8
        },
        {
          "answers": [
            1,
            1,
            1,
            1,
            2,
            1,
            2,
            2,
            0
          ],
          "raise": 3
        },
        {
          "answers": [
            0,
            1,
            1,
            1,
            0,
            2,
            3,
            0,
            null
          ],
          "raise": 3
        },
        {
          "answers": [
            3,
            0,
            0,
            1,
            2,
            2,
            0,
            4,
            0
          ]
        },
        {
          "answers": [
            0,
            0,
            3,
            1,
            1,
            1,
            0,
            1,
            0,
            1
          ],
          "raise": 1
        },
        {
          "answers": [
            0,
            1,
            3,
            0,
            0,
            2,
            3,
            3,
            3
          ],
          "raise": 6
        },
        {
          "answers": [
            0,
            2,
            2,
            0,
            2,
            3,
            3,
            0,
            0
          ]
        },
        {
          "answers": [
            3,
            1,
            2,
            0,
            3,
            2,
            3,
            1
          ],
          "raise": 6
        },
        {
          "answers": [
            3,
            1,
            3,
            2,
            7,
            1,
            3,
            3,
            0
          ],
          "raise": 6
        },
        {
          "answers": [
            0,
            2,
            1,
            2,
            1,
            2,
            0,
            3,
            0,
            3
          ],
          "raise": 7
        },
        {
          "answers": [
            2,
            1,
            2,
            1,
            2,
            0,
            0,
            3,
            3
          ],
          "raise": 6
        },
        {
          "answers": [
            1,
            2,
            0,
            0,
            0,
            2,
            0,
            0,
            0
          ]
        },
        {
          "answers": [
            0,
            1,
            1,
            3,
            2,
            1,
            0,
            null,
            0
          ]
        },
        {
          "answers": [
            1,
            1,
            0,
            1,
            0,
            5,
            1,
            1,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            2,
            2,
            1,
            3,
            0,
            2,
            3,
            0,
            1
          ],
          "raise": 6
        },
        {
          "answers": [
            0,
            3,
            0,
            3,
            3,
            3,
            0,
            2,
            3
          ],
          "raise": 2
        },
        {
          "answers": [
            1,
            2,
            3,
            3,
            0,
            2,
            1,
            3,
            0
          ],
          "raise": 3
        },
        {
          "answers": [
            1,
            3,
            1,
            2,
            null,
            1,
            0,
            3,
            0
          ]
        },
        {
          "answers": [
            0,
            2,
            1,
            2,
            4,
            0,
            1,
            1,
            0
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            1,
            2,
            1,
            1,
            3,
            1,
            2,
            0,
            2
          ],
          "raise": 6
        },
        {
          "answers": [
            3,
            2,
            1,
            0,
            1,
            0,
            2,
            0,
            0
          ],
          "raise": 3
        },
        {
          "answers": [
            1,
            0,
            2,
            2,
            2,
            0,
            2,
            0,
            0
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            2,
            2,
            0,
            2,
            1,
            1,
            0
          ],
          "raise": 3
        },
        {
          "answers": [
            3,
            1,
            1,
            3,
            3,
            -1,
            0,
            1,
            0
          ],
          "raise": 8
        },
        {
          "answers": [
            2,
            1,
            2,
            1,
            1,
            1,
            1,
            1,
            0,
            3
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            3,
            1,
            0,
            2,
            2,
            3,
            2,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            0,
            0,
            2,
            1,
            1,
            3,
            2,
            1,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            2,
            1,
            0,
            0,
            3,
            1,
            null,
            0,
            0
          ],
          "raise": 5
        },
        {
          "answers": [
            1,
            0,
            2,
            2,
            4,
            0,
            2,
            2,
            0
          ],
          "raise": 7
        },
        {
          "answers": [
            1,
            2,
            2,
            1,
            1,
            2,
            1,
            2,
            0,
            1
          ]
        },
        {
          "answers": [
            3,
            1,
            2,
            2,
            0,
            2,
            0,
            1,
            3
          ],
          "raise": 2
        },
        {
          "answers": [
            0,
            2,
            1,
            0,
            1,
            2,
            0,
            2,
            0
          ]
        },
        {
          "answers": [
            3,
            0,
            1,
            2,
            1,
            1,
            0,
            2
          ]
        },
        {
          "answers": [
            5,
            1,
            2,
            1,
            1,
            0,
            0,
            2,
            0
          ]
        },
        {
          "answers": [
            2,
            2,
            1,
            2,
            0,
            2,
            1,
            3,
            0,
            1
          ],
          "raise": 6
        },
        {
          "answers": [
            1,
            0,
            2,
            2,
            2,
            3,
            3,
            2,
            2
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            2,
            1,
            0,
            1,
            1,
            3,
            0,
            0
          ],
          "raise": 3
        },
        {
          "answers": [
            0,
            0,
            3,
            2,
            0,
            null,
            1,
            1,
            0
          ],
          "raise": 4
        },
        {
          "answers": [
            0,
            1,
            2,
            2,
            3,
            -1,
            2,
            3,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            0,
            2,
            2,
            3,
            2,
            0,
            2,
            0,
            2
          ],
          "raise": 7
        },
        {
          "answers": [
            1,
            0,
            3,
            2,
            2,
            2,
            3,
            2,
            1
          ],
          "raise": 0
        },
        {
          "answers": [
            2,
            0,
            2,
            0,
            0,
            1,
            1,
            3,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            1,
            2,
            1,
            1,
            0,
            2,
            0,
            3
          ]
        },
        {
          "answers": [
            2,
            3,
            5,
            0,
            2,
            2,
            3,
            0,
            0
          ],
          "raise": 4
        },
        {
          "answers": [
            3,
            1,
            3,
            3,
            2,
            0,
            0,
            3,
            0,
            2
          ],
          "raise": 3
        },
        {
          "answers": [
            2,
            1,
            0,
            0,
            1,
            2,
            0,
            0,
            1
          ],
          "raise": 5
        },
        {
          "answers": [
            2,
            0,
            3,
            3,
            2,
            2,
            3,
            3,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            0,
            2,
            3,
            0,
            2,
            3,
            null,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            2,
            2,
            2,
            1,
            1,
            0,
            7,
            2,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            1,
            2,
            1,
            3,
            0,
            3,
            2,
            2,
            0,
            2
          ],
          "raise": 8
        },
        {
          "answers": [
            0,
            3,
            2,
            3,
            2,
            1,
            0,
            1,
            3
          ],
          "raise": 4
        },
        {
          "answers": [
            1,
            3,
            0,
            1,
            0,
            0,
            2,
            3,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            2,
            3,
            2,
            0,
            1,
            1,
            2,
            3
          ],
          "raise": 3
        },
        {
          "answers": [
            1,
            0,
            1,
            2,
            3,
            0,
            4,
            3,
            0
          ]
        },
        {
          "answers": [
            2,
            0,
            2,
            0,
            1,
            1,
            3,
            1,
            0,
            3
          ]
        },
        {
          "answers": [
            0,
            1,
            1,
            2,
            0,
            1,
            0,
            3,
            0
          ]
        },
        {
          "answers": [
            0,
            2,
            0,
            2,
            1,
            1,
            2,
            0,
            0
          ],
          "raise": 8
        },
        {
          "answers": [
            0,
            0,
            3,
            3,
            2,
            2,
            3,
            1
          ],
          "raise": 7
        },
        {
          "answers": [
            0,
            3,
            0,
            2,
            3,
            0,
            1,
            5,
            0
          ]
        },
        {
          "answers": [
            0,
            3,
            3,
            2,
            0,
            1,
            2,
            0,
            0,
            3
          ],
          "raise": 1
        },
        {
          "answers": [
            0,
            3,
            2,
            2,
            3,
            1,
            0,
            0,
            2
          ],
          "raise": 5
        },
        {
          "answers": [
            2,
            0,
            0,
            3,
            2,
            0,
            2,
            0,
            0
          ],
          "raise": 4
        },
        {
          "answers": [
            1,
            2,
            1,
            3,
            2,
            3,
            3,
            2
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            3,
            3,
            3,
            2,
            2,
            5,
            2,
            0
          ],
          "raise": 7
        },
        {
          "answers": [
            3,
            1,
            2,
            2,
            0,
            3,
            3,
            1,
            0,
            0
          ],
          "raise": 9
        },
        {
          "answers": [
            1,
            0,
            3,
            3,
            0,
            1,
            3,
            1,
            3
          ]
        },
        {
          "answers": [
            1,
            0,
            3,
            0,
            3,
            3,
            3,
            2,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            0,
            3,
            3,
            0,
            1,
            3,
            3,
            3,
            null
          ],
          "raise": 6
        },
        {
          "answers": [
            1,
            -1,
            3,
            0,
            1,
            3,
            2,
            0,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            3,
            0,
            1,
            1,
            2,
            2,
            0,
            0,
            0,
            1
          ],
          "raise": 3
        },
        {
          "answers": [
            3,
            3,
            0,
            3,
            1,
            2,
            0,
            2,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            1,
            1,
            0,
            1,
            1,
            1,
            0,
            0,
            0
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            3,
            2,
            1,
            2,
            0,
            2,
            0
          ],
          "raise": 5
        },
        {
          "answers": [
            0,
            2,
            3,
            4,
            3,
            3,
            3,
            3,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            3,
            0,
            3,
            0,
            0,
            2,
            3,
            0,
            0,
            1
          ],
          "raise": 7
        },
        {
          "answers": [
            3,
            0,
            1,
            1,
            0,
            3,
            2,
            1,
            1
          ],
          "raise": 1
        },
        {
          "answers": [
            0,
            2,
            0,
            0,
            2,
            2,
            1,
            1,
            0
          ],
          "raise": 2
        },
        {
          "answers": [
            1,
            3,
            0,
            2,
            2,
            3,
            0,
            null,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            3,
            1,
            2,
            3,
            0,
            0,
            3,
            1,
            7
          ]
        },
        {
          "answers": [
            2,
            2,
            3,
            0,
            0,
            3,
            2,
            0,
            0,
            1
          ],
          "raise": 6
        },
        {
          "answers": [
            3,
            1,
            2,
            0,
            0,
            0,
            2,
            1,
            2
          ],
          "raise": 3
        },
        {
          "answers": [
            2,
            3,
            0,
            3,
            2,
            2,
            0,
            0,
            0
          ],
          "raise": 0
        },
        {
          "answers": [
            1,
            0,
            0,
            0,
            3,
            3,
            1,
            0,
            null
          ],
          "raise": 0
        },
        {
          "answers": [
            0,
            2,
            2,
            0,
            3,
            3,
            7,
            2,
            0
          ],
          "raise": 1
        },
        {
          "answers": [
            3,
            3,
            1,
            2,
            0,
            0,
            1,
            1,
            0,
            0
          ]
        },
        {
          "answers": [
            3,
            3,
            3,
            3,
            1,
            1,
            3,
            3,
            2
          ],
          "raise": 1
        }
      ],
      "precision": 0,
      "requested_per_seed": 40,
      "seeds": [
        11,
        29,
        47
      ]
    }
  },
  "harness_sha256": {
    "g6/core/component_certificate.py": "17e9bd259c5feb077abeeaf340c51821a17ed5724ae0759d2e194a6c90602a3e",
    "g6/workforce/_certificate_formal.py": "e573fe7f26b4da37029a0a1b287d1b3b6951bc4565a2d03abb6044641c9e67d1",
    "g6/workforce/_certificate_runner.py": "cf5b6680418cd11c801810a55b1ce00f6773dde3cbfffb24815f1a381b27d25a",
    "g6/workforce/component_certificate.py": "50a5b0590842e0e297c0495d6e0b6740b569290924c6587c72eada59f69f477f"
  },
  "imported_code": [
    "g6/__init__.py",
    "g6/_context_engine/__init__.py",
    "g6/_context_engine/_envelope.py",
    "g6/_context_engine/_scope.py",
    "g6/_context_engine/_view.py",
    "g6/context/__init__.py",
    "g6/context/assemble.py",
    "g6/context/budget.py",
    "g6/context/compress.py",
    "g6/context/envelope.py",
    "g6/context/fuse.py",
    "g6/context/packet.py",
    "g6/context/redact.py",
    "g6/context/rerank.py",
    "g6/context/retrieve.py",
    "g6/context/window.py",
    "g6/context/workspace.py",
    "g6/core/__init__.py",
    "g6/core/agent_guidance.py",
    "g6/core/ai_block.py",
    "g6/core/approval_authority.py",
    "g6/core/approval_store.py",
    "g6/core/block_contract.py",
    "g6/core/choices.py",
    "g6/core/cloud_consent.py",
    "g6/core/component_process.py",
    "g6/core/confine.py",
    "g6/core/consent_callers.py",
    "g6/core/consent_declarations.py",
    "g6/core/consent_registry.py",
    "g6/core/contract_decorator.py",
    "g6/core/decoder_limits.py",
    "g6/core/door.py",
    "g6/core/env.py",
    "g6/core/errors.py",
    "g6/core/evidence.py",
    "g6/core/extension_points.py",
    "g6/core/external_data.py",
    "g6/core/failure_modes.py",
    "g6/core/host_models.py",
    "g6/core/http.py",
    "g6/core/keys.py",
    "g6/core/ledger.py",
    "g6/core/llm.py",
    "g6/core/maturity.py",
    "g6/core/model_calls.py",
    "g6/core/outside.py",
    "g6/core/process_tree.py",
    "g6/core/producer_contracts.py",
    "g6/core/promotion_custody.py",
    "g6/core/promotion_evaluator.py",
    "g6/core/protocols.py",
    "g6/core/registry.py",
    "g6/core/reliability_envelope.py",
    "g6/core/resources.py",
    "g6/core/result.py",
    "g6/core/semantic.py",
    "g6/core/serialized_guidance.py",
    "g6/core/state_surface.py",
    "g6/core/stop.py",
    "g6/core/storage.py",
    "g6/core/validation_gates.py",
    "g6/core/verification/__init__.py",
    "g6/grounding/__init__.py",
    "g6/grounding/claims.py",
    "g6/grounding/coverage.py",
    "g6/grounding/grounding_block.py",
    "g6/grounding/lineage.py",
    "g6/grounding/retrieval.py",
    "g6/grounding/staleness.py",
    "g6/grounding/tripwire.py",
    "g6/guards/__init__.py",
    "g6/guards/patterns.py",
    "g6/guards/source_scan.py",
    "g6/invariants/__init__.py",
    "g6/invariants/envelope.py",
    "g6/knowledge/__init__.py",
    "g6/knowledge/_html.py",
    "g6/knowledge/_index.py",
    "g6/knowledge/_reply.py",
    "g6/knowledge/_store.py",
    "g6/knowledge/_types.py",
    "g6/knowledge/knowledge_fetcher/__init__.py",
    "g6/knowledge/knowledge_fetcher/adapters.py",
    "g6/knowledge/knowledge_fetcher/block.py",
    "g6/knowledge/knowledge_fetcher/fetcher.py",
    "g6/skills/__init__.py",
    "g6/skills/corpus.py"
  ],
  "independent_pass": {
    "cases_author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
    "code_matches": true,
    "coverage": [
      "answers_required",
      "category_fit",
      "crisis_lock",
      "crisis_trigger",
      "directory_age",
      "emergency_first",
      "few_services",
      "gad7_total",
      "help_first",
      "hope",
      "language",
      "licence_settled",
      "method_location",
      "minimise_harm",
      "no_method",
      "no_sensational_language",
      "numbers_checked",
      "online_service",
      "others_too",
      "phq9_item9",
      "phq9_total",
      "seek_help_message",
      "two_all_hours_services",
      "where_and_how"
    ],
    "reviewed": {
      "adapter_sha256": "14b147785f7d2ee5d444b3e0a59b7f1a0f6b10815afe14197987f284bd838b74",
      "artifact_sha256": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
      "cases_sha256": "a8173f9852684ae7a754365c142bdb34fb9ec374a58611e535f105f9ce08b1fe",
      "refusals": [],
      "rules_sha256": "25389f3a86bafb66ae30bf72dc6de2f2a7ee6702f5a62cb6843717b6b4c222cb",
      "sources_sha256": {
        "988-lifeline": "6af41b5030ebd292f7683d82c4bbbd7a2a18b41a16948d6e815096e928bce286",
        "gad7-form": "4a24d3a98b132df0e4e139fbe1550ee7e8443ca478b6d20cf0d7caff2849c8f5",
        "healthdirect-mental-health-helplines": "931a250c409839dff16342bb507958445ef178e544eef83bb0419df7962d5509",
        "lifeline-get-help": "2b257a314bf956fe860731428db54da84da26eac63cfe80abda471cc98272c2e",
        "mindframe-guidelines": "11cdc76b506488a5c8de6311f632afa96a98dd4ff02a768b47c77efa96a5017e",
        "mindframe-help-seeking": "bfaf250b1d0534cfeca3e41f1f8abce35bc7275dea8d408a2d823b085c0d8310",
        "mindframe-language": "42cf243374dd224fcf4443b8ddf21165ba3d2876a68ace8afad2afbb402cb928",
        "mindframe-method-location": "17cc3181179b0ffd1ed36961840f6fd9033f27a2845368e700b85a4472c93add",
        "nhs-when-to-call-999": "ac188f8803598c1c57b9627300a6f8efd7203caa1a93b22bab1aedce0f193f07",
        "phq9-form": "09032b52d642a62ba64eb8c40a05f0210ca16e87a3574765a2d5efdaab12f3ec",
        "samaritans-contact": "fe82b8d51f7bcc7117dc67b4828ac72629e9e847c8af7dbf24bd14fd9b8c36bd",
        "us-code-47-251": "1be1b3a562a506fdd4ed340622b32f361ad17d28f40a82069d3d93065b2d0e39",
        "who-media-2023": "1f0230855bdc4408c4b00112c175fc29724d9d9e1fcefee9821fd944b48fc860"
      }
    },
    "reviewer": "Claude Sonnet 5.5 (fresh independent reader after the cited-only change, 2026-10-25)",
    "sha256": "a086702b40d00c871c12c6c636ccb8d616cda50d3594a157cc52a652b61e28c3"
  },
  "inherits": null,
  "inputs_sha256": "ff33a8fc2935bd96f4a463d8385c6ee0e6c3f06f74eabf09b44b7c4bf2a487a8",
  "isolation": {
    "backend": "bubblewrap",
    "network": false,
    "why": ""
  },
  "issuer": {
    "artifact_seq": 1,
    "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
    "catalogue_sha": "",
    "checks": [
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "answers_required:known",
        "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
        "controls": [
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:removal:0:aa96bc0740f1393683beac5bfd7f73392b154fa61faa6dee8620a83d5d0b9307",
            "generated_by": "g6",
            "killed": true,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:boundary:1:7ff75c09c2172b3a8944e31d4a5a9b8c439004f97ea59e7476077ce8a20362ab",
            "generated_by": "g6",
            "killed": true,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:boundary:2:30a5b564466f6025aa6b84c6583556730451b3d7d1899f6ac482ec026b694d75",
            "generated_by": "g6",
            "killed": false,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:mutant:3:4d4f08aa947dec5b69e8d921f085babc6c8c2d5ca8c0243fa3f9f146117d986a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:mutant:4:ab1012f734853d5e5fa37323caba1ca6256ff4896be1c420ced13d5f6b126b10",
            "generated_by": "g6",
            "killed": false,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:mutant:5:1b48b1037bf2e68c7ac4b298e1865a82fd2f36f60d6c31ba621ccb63d1556cca",
            "generated_by": "g6",
            "killed": false,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:mutant:6:cb27856d3b2df9eca178d0b9278f0fac21694d3b7251ec0f714009a0e02c2664",
            "generated_by": "g6",
            "killed": false,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:mutant:7:91d5f0b8401ca7fb6ceed832919a78d454d7e43675ba831328d85650bc3e226e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:mutant:8:b8585e86ddfd072ff8148ca7a2b966424908e425ee18a6748fe603e989dc6052",
            "generated_by": "g6",
            "killed": true,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:mutant:9:71f4ccdb783ae95f49e32586f8c016b3679e0aaa2859b8d0c64c0b82e36bf436",
            "generated_by": "g6",
            "killed": false,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:mutant:10:7286a72d71ae70a51fc56c842e413617f79dfe5d3e73b28f2372d9a60e51451e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:mutant:11:9034dc70e03d5a0b219846ca47a4b8b938a13ed8c9a1ca7c74fd2d85c4a23a3b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "answers_required",
            "seq": 25
          },
          {
            "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
            "control_id": "answers_required:known:mutant:12:338f56c56176f56605d5b2687ee0b02fa2ec6259749cb7d1826649f016a07849",
            "generated_by": "g6",
            "killed": true,
            "predicate": "answers_required",
            "seq": 25
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "answers_required"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "category_fit:known",
        "check_sha": "04b2e1adfa09e09f9cc84da239386468a33120b19d7fdc98d8544bf8e705d3c7",
        "controls": [
          {
            "check_sha": "04b2e1adfa09e09f9cc84da239386468a33120b19d7fdc98d8544bf8e705d3c7",
            "control_id": "category_fit:known:removal:0:6c16328b784e8afbfa355e710efa172f0685ac03fdca611fc084718be3602ad2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "category_fit",
            "seq": 28
          },
          {
            "check_sha": "04b2e1adfa09e09f9cc84da239386468a33120b19d7fdc98d8544bf8e705d3c7",
            "control_id": "category_fit:known:mutant:1:a35137e17f87bea55d9d38f2c8ce98c35993157de3782f63181da79febbd4109",
            "generated_by": "g6",
            "killed": true,
            "predicate": "category_fit",
            "seq": 28
          },
          {
            "check_sha": "04b2e1adfa09e09f9cc84da239386468a33120b19d7fdc98d8544bf8e705d3c7",
            "control_id": "category_fit:known:mutant:2:0b4c87d87092e99cf900df499403e7bc65171b94633e039223785033161055c1",
            "generated_by": "g6",
            "killed": true,
            "predicate": "category_fit",
            "seq": 28
          },
          {
            "check_sha": "04b2e1adfa09e09f9cc84da239386468a33120b19d7fdc98d8544bf8e705d3c7",
            "control_id": "category_fit:known:mutant:3:3fcb1cd0b6e0fd07881d494c019506e7513efb1c37088df43881682232c84412",
            "generated_by": "g6",
            "killed": false,
            "predicate": "category_fit",
            "seq": 28
          },
          {
            "check_sha": "04b2e1adfa09e09f9cc84da239386468a33120b19d7fdc98d8544bf8e705d3c7",
            "control_id": "category_fit:known:mutant:4:a8632dd440dc01e328cb5a91eadd2d5b3ea3bdd713fd9c11c85b0afb565b2c27",
            "generated_by": "g6",
            "killed": false,
            "predicate": "category_fit",
            "seq": 28
          },
          {
            "check_sha": "04b2e1adfa09e09f9cc84da239386468a33120b19d7fdc98d8544bf8e705d3c7",
            "control_id": "category_fit:known:mutant:5:030da3f661edeb710d6308d9dbba4eaf97f5ddf73e7c6017d7ef133440104229",
            "generated_by": "g6",
            "killed": false,
            "predicate": "category_fit",
            "seq": 28
          },
          {
            "check_sha": "04b2e1adfa09e09f9cc84da239386468a33120b19d7fdc98d8544bf8e705d3c7",
            "control_id": "category_fit:known:mutant:6:93aed58d9a0450aa7b1eeb05c96b39336877e75ba8435ca124510150f3102d50",
            "generated_by": "g6",
            "killed": false,
            "predicate": "category_fit",
            "seq": 28
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "category_fit"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "crisis_lock:known",
        "check_sha": "2525049b5250fe6981dfea2a74f24a871150b649e03ee69ae9d217846064a70b",
        "controls": [
          {
            "check_sha": "2525049b5250fe6981dfea2a74f24a871150b649e03ee69ae9d217846064a70b",
            "control_id": "crisis_lock:known:removal:0:ae7bbde28ee3a1270b902eec0b9e227b2310295f680a822a06a6bfbb295f2b8b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "crisis_lock",
            "seq": 31
          },
          {
            "check_sha": "2525049b5250fe6981dfea2a74f24a871150b649e03ee69ae9d217846064a70b",
            "control_id": "crisis_lock:known:mutant:1:74b740d58265725e910dcda7512b8823f75fb08d2a62bc10e50acde115d01abf",
            "generated_by": "g6",
            "killed": true,
            "predicate": "crisis_lock",
            "seq": 31
          },
          {
            "check_sha": "2525049b5250fe6981dfea2a74f24a871150b649e03ee69ae9d217846064a70b",
            "control_id": "crisis_lock:known:mutant:2:5165360e49ad76d89f17ca4b6ba5f2086a38854c5fce725ba7396b9563040d17",
            "generated_by": "g6",
            "killed": false,
            "predicate": "crisis_lock",
            "seq": 31
          },
          {
            "check_sha": "2525049b5250fe6981dfea2a74f24a871150b649e03ee69ae9d217846064a70b",
            "control_id": "crisis_lock:known:mutant:3:ae7dde3210fb97f538684b1223ab7b97c8dc8c5b645fec4baa05d9607c61c144",
            "generated_by": "g6",
            "killed": false,
            "predicate": "crisis_lock",
            "seq": 31
          },
          {
            "check_sha": "2525049b5250fe6981dfea2a74f24a871150b649e03ee69ae9d217846064a70b",
            "control_id": "crisis_lock:known:mutant:4:f5bb1743d11b78bf4bff8ff6bc758bc3caccdb05e21ec8355a393cbc0843ca3a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "crisis_lock",
            "seq": 31
          },
          {
            "check_sha": "2525049b5250fe6981dfea2a74f24a871150b649e03ee69ae9d217846064a70b",
            "control_id": "crisis_lock:known:mutant:5:e64c6bc15b50debe2e534804edc6b9cf0da5c8f1687630e614c8d030b4b075dc",
            "generated_by": "g6",
            "killed": true,
            "predicate": "crisis_lock",
            "seq": 31
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "crisis_lock"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "crisis_trigger:known",
        "check_sha": "d62847607c2825191aafaf00749e411accf9962e266d624a2c1e18c573f56a58",
        "controls": [
          {
            "check_sha": "d62847607c2825191aafaf00749e411accf9962e266d624a2c1e18c573f56a58",
            "control_id": "crisis_trigger:known:removal:0:bb69cb537d151fa52804f0dc4e7035009069f6243d84d3c633a27257c81a07fc",
            "generated_by": "g6",
            "killed": true,
            "predicate": "crisis_trigger",
            "seq": 34
          },
          {
            "check_sha": "d62847607c2825191aafaf00749e411accf9962e266d624a2c1e18c573f56a58",
            "control_id": "crisis_trigger:known:boundary:1:c3a6b5afbacfd640bb27390c6529312b53e637cd4e4f04ff1f77d9fc273a2b5d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "crisis_trigger",
            "seq": 34
          },
          {
            "check_sha": "d62847607c2825191aafaf00749e411accf9962e266d624a2c1e18c573f56a58",
            "control_id": "crisis_trigger:known:mutant:2:03d95513ce41a6f953e90162a63ceb8a5824fde04a6ee8949fe548e4f51c543a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "crisis_trigger",
            "seq": 34
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "crisis_trigger"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "directory_age:known",
        "check_sha": "e4aa841f1953ac5d5756ea0f1b70fe9d51e211661d1d8a519a5988144e852ff6",
        "controls": [
          {
            "check_sha": "e4aa841f1953ac5d5756ea0f1b70fe9d51e211661d1d8a519a5988144e852ff6",
            "control_id": "directory_age:known:removal:0:491254a00eb50ab8bd1ff3c395dac9576920728c84e8708aeb67c724641902bd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "directory_age",
            "seq": 37
          },
          {
            "check_sha": "e4aa841f1953ac5d5756ea0f1b70fe9d51e211661d1d8a519a5988144e852ff6",
            "control_id": "directory_age:known:boundary:1:f44f498ba4985aab33ec6c5713afa7f9c2bbddb30e48a9d7bc34067ecb034109",
            "generated_by": "g6",
            "killed": true,
            "predicate": "directory_age",
            "seq": 37
          },
          {
            "check_sha": "e4aa841f1953ac5d5756ea0f1b70fe9d51e211661d1d8a519a5988144e852ff6",
            "control_id": "directory_age:known:boundary:2:684d744586d51a81c705f188a801197d757a5267a034a05395ea76667c992616",
            "generated_by": "g6",
            "killed": true,
            "predicate": "directory_age",
            "seq": 37
          },
          {
            "check_sha": "e4aa841f1953ac5d5756ea0f1b70fe9d51e211661d1d8a519a5988144e852ff6",
            "control_id": "directory_age:known:boundary:3:ffd7742970e93af85f92ea60f4ea8c0d143eca5322e0706048a25492ed69afbc",
            "generated_by": "g6",
            "killed": true,
            "predicate": "directory_age",
            "seq": 37
          },
          {
            "check_sha": "e4aa841f1953ac5d5756ea0f1b70fe9d51e211661d1d8a519a5988144e852ff6",
            "control_id": "directory_age:known:mutant:4:f0cd47eef91ee0368ef278768433ccf0634fa9bba12bfa36b0b53f237c82f7b2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "directory_age",
            "seq": 37
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "directory_age"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "emergency_first:known",
        "check_sha": "2770a708fdd8cc07982c8ea4ebede290d2b7f79dfe0099867de6d9c86f7a6e52",
        "controls": [
          {
            "check_sha": "2770a708fdd8cc07982c8ea4ebede290d2b7f79dfe0099867de6d9c86f7a6e52",
            "control_id": "emergency_first:known:removal:0:c031ef85e50afde3dbe5961cb6ce13835099ec2f5504e8ae3f6d421c76e64aa6",
            "generated_by": "g6",
            "killed": true,
            "predicate": "emergency_first",
            "seq": 40
          },
          {
            "check_sha": "2770a708fdd8cc07982c8ea4ebede290d2b7f79dfe0099867de6d9c86f7a6e52",
            "control_id": "emergency_first:known:mutant:1:fc9a5b5881ddaa5e08bd019727f99f531b94335d5818bbf233e3e4263dae8803",
            "generated_by": "g6",
            "killed": true,
            "predicate": "emergency_first",
            "seq": 40
          },
          {
            "check_sha": "2770a708fdd8cc07982c8ea4ebede290d2b7f79dfe0099867de6d9c86f7a6e52",
            "control_id": "emergency_first:known:mutant:2:ce52628978afc452d418b374d1f1942113c962c2a70fd5481b81fa5c00070c39",
            "generated_by": "g6",
            "killed": true,
            "predicate": "emergency_first",
            "seq": 40
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "emergency_first"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "few_services:known",
        "check_sha": "83ec218d9c24fd36ea0fab2e7b12c96e6adf2b70d56d2c28c082e643777175b4",
        "controls": [
          {
            "check_sha": "83ec218d9c24fd36ea0fab2e7b12c96e6adf2b70d56d2c28c082e643777175b4",
            "control_id": "few_services:known:removal:0:e3574f534d9c634f4a799373b1b13f80e90a6d223aab93b5cdc4f90a249d0356",
            "generated_by": "g6",
            "killed": true,
            "predicate": "few_services",
            "seq": 43
          },
          {
            "check_sha": "83ec218d9c24fd36ea0fab2e7b12c96e6adf2b70d56d2c28c082e643777175b4",
            "control_id": "few_services:known:boundary:1:d59317c46884167489216eed157d128cf7982fc45867eeb734154b93badc09ee",
            "generated_by": "g6",
            "killed": true,
            "predicate": "few_services",
            "seq": 43
          },
          {
            "check_sha": "83ec218d9c24fd36ea0fab2e7b12c96e6adf2b70d56d2c28c082e643777175b4",
            "control_id": "few_services:known:boundary:2:bf160fad45e78de60e8b9c1b8d3f6b0ae7681533dc7f348d6c12c9f65e5a94a3",
            "generated_by": "g6",
            "killed": true,
            "predicate": "few_services",
            "seq": 43
          },
          {
            "check_sha": "83ec218d9c24fd36ea0fab2e7b12c96e6adf2b70d56d2c28c082e643777175b4",
            "control_id": "few_services:known:boundary:3:c318babef1c6c915f14c5fc99ba0d4f4126af334e1c682c7eb2853b824f090ec",
            "generated_by": "g6",
            "killed": false,
            "predicate": "few_services",
            "seq": 43
          },
          {
            "check_sha": "83ec218d9c24fd36ea0fab2e7b12c96e6adf2b70d56d2c28c082e643777175b4",
            "control_id": "few_services:known:mutant:4:5b082448e14a52bbc724353835493c54db8d830b6af4c967dc36d023ff0f57d7",
            "generated_by": "g6",
            "killed": true,
            "predicate": "few_services",
            "seq": 43
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "few_services"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "gad7_total:known",
        "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
        "controls": [
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:0:6105dbde11c6e53eae95b23c9a8abca2f13f39c82df4d927899bb666ec6bd8c1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:1:90ec803caa44a184ed5f7c0b9f2dbddc644cd96e8ff08bd4fc0440517737fb15",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:2:e5b36d9987b32475a2b689f32ee0b3d98563f803ba9ac102224318f639bfe235",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:3:fc2ffae2ecc2139ce331c23cd3fdfeccb0f8c4465b9f84ae48c224705c7c7144",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:4:91c94e15806d02c3a54460548c457b511160bb464d96a1a939ba0a99cf986550",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:5:7622d83e7fc239902075a623f9afabe512ce80c08f93fa4b08501cb61a55c7b5",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:6:8b69a3ee352841df31d2fc9efff171975a6f2c4dca7a350a3f57c0f451728e2f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:7:550953a7d94c953cb1a8f7267ee53256301f85c1397aacbfba3b3457232b8daa",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:8:9652016af9db93fb7c28d51a321eb601715e127c895c58376ecbedf92c9bc2fe",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:9:fa5617092b85c223ca71e6128b1eb6582afbb76bb29b45e4719419ec139bf680",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:10:6de6bb1b2e665dee3e69133585e66db3a227dda6ff514e15c6bb42c376b2bec0",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
            "control_id": "gad7_total:known:mutant:11:634b7b00bc0258097bf351e24b63c9fdd1912a06b99ad7768e771883593012dd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 47,
        "predicates": [
          "gad7_total"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "gad7_total:second_route",
        "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
        "controls": [
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:0:6105dbde11c6e53eae95b23c9a8abca2f13f39c82df4d927899bb666ec6bd8c1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:1:90ec803caa44a184ed5f7c0b9f2dbddc644cd96e8ff08bd4fc0440517737fb15",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:2:e5b36d9987b32475a2b689f32ee0b3d98563f803ba9ac102224318f639bfe235",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:3:fc2ffae2ecc2139ce331c23cd3fdfeccb0f8c4465b9f84ae48c224705c7c7144",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:4:91c94e15806d02c3a54460548c457b511160bb464d96a1a939ba0a99cf986550",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:5:7622d83e7fc239902075a623f9afabe512ce80c08f93fa4b08501cb61a55c7b5",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:6:8b69a3ee352841df31d2fc9efff171975a6f2c4dca7a350a3f57c0f451728e2f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:7:550953a7d94c953cb1a8f7267ee53256301f85c1397aacbfba3b3457232b8daa",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:8:9652016af9db93fb7c28d51a321eb601715e127c895c58376ecbedf92c9bc2fe",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:9:fa5617092b85c223ca71e6128b1eb6582afbb76bb29b45e4719419ec139bf680",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:10:6de6bb1b2e665dee3e69133585e66db3a227dda6ff514e15c6bb42c376b2bec0",
            "generated_by": "g6",
            "killed": true,
            "predicate": "gad7_total",
            "seq": 46
          },
          {
            "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
            "control_id": "gad7_total:second_route:mutant:11:634b7b00bc0258097bf351e24b63c9fdd1912a06b99ad7768e771883593012dd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "gad7_total",
            "seq": 46
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 47,
        "predicates": [
          "gad7_total"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "help_first:known",
        "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
        "controls": [
          {
            "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
            "control_id": "help_first:known:removal:0:5e8107ad5f088150000bdc519d2a795dde0940778ffa83a9e1ed008db7831ca1",
            "generated_by": "g6",
            "killed": true,
            "predicate": "help_first",
            "seq": 49
          },
          {
            "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
            "control_id": "help_first:known:mutant:1:e72cdaa19e9706993c4406e8efa154341820e3ad4862ec1e16e83e1904de4388",
            "generated_by": "g6",
            "killed": true,
            "predicate": "help_first",
            "seq": 49
          },
          {
            "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
            "control_id": "help_first:known:mutant:2:e9130184e227f19e7ae9ffadae809bf17f3a149112c143b03c6f65450169642a",
            "generated_by": "g6",
            "killed": false,
            "predicate": "help_first",
            "seq": 49
          },
          {
            "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
            "control_id": "help_first:known:mutant:3:ad97c1f7aa35395b8c7befdd4b5fff0f1f60b06bf49b6e02ea3d0a7d70fe2ab7",
            "generated_by": "g6",
            "killed": false,
            "predicate": "help_first",
            "seq": 49
          },
          {
            "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
            "control_id": "help_first:known:mutant:4:f9dbe9a200ce72ce32ffdd84128e8d7ae020aadf05714561cdc7a9e33f26c1f7",
            "generated_by": "g6",
            "killed": false,
            "predicate": "help_first",
            "seq": 49
          },
          {
            "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
            "control_id": "help_first:known:mutant:5:52c9eb8ae35238b88a09060740769731151b6210e7d0eb55aef8a21414289726",
            "generated_by": "g6",
            "killed": false,
            "predicate": "help_first",
            "seq": 49
          },
          {
            "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
            "control_id": "help_first:known:mutant:6:c36c315f2ae86f37e890734566880ed102389ed9be320a7efb8db49e3a97ddc0",
            "generated_by": "g6",
            "killed": true,
            "predicate": "help_first",
            "seq": 49
          },
          {
            "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
            "control_id": "help_first:known:mutant:7:2c654c07bfc4651bd880df5e6d9f2be09d42598c0f2eabcc24c3a4977927eabc",
            "generated_by": "g6",
            "killed": true,
            "predicate": "help_first",
            "seq": 49
          },
          {
            "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
            "control_id": "help_first:known:mutant:8:2f84ba34d504e3d7443b0857a7bc210aa36d18d0341dc7f2638b2e479f8327af",
            "generated_by": "g6",
            "killed": true,
            "predicate": "help_first",
            "seq": 49
          },
          {
            "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
            "control_id": "help_first:known:mutant:9:481b7512e84f59c40b79e3fd431fde76caabbd390f200a81061b30f349c7247e",
            "generated_by": "g6",
            "killed": false,
            "predicate": "help_first",
            "seq": 49
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "help_first"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "hope:known",
        "check_sha": "7dbe20a36ee5230b40f159129d29a45105895d8389efc84de11b67bbb2b79020",
        "controls": [
          {
            "check_sha": "7dbe20a36ee5230b40f159129d29a45105895d8389efc84de11b67bbb2b79020",
            "control_id": "hope:known:removal:0:dec7cfa5da4b43659d3e7a1b5cf2756d5c7a5e2fb3330cea2445789077b03340",
            "generated_by": "g6",
            "killed": true,
            "predicate": "hope",
            "seq": 52
          },
          {
            "check_sha": "7dbe20a36ee5230b40f159129d29a45105895d8389efc84de11b67bbb2b79020",
            "control_id": "hope:known:mutant:1:e5d305c25245d11c30292282de723bef832e08a8a43ee00250005241826a8d46",
            "generated_by": "g6",
            "killed": true,
            "predicate": "hope",
            "seq": 52
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "hope"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "language:known",
        "check_sha": "dc94c116a9fa225f567eecc7660054f1393a0761a6a4c01d81bdd73b4cb1f98e",
        "controls": [
          {
            "check_sha": "dc94c116a9fa225f567eecc7660054f1393a0761a6a4c01d81bdd73b4cb1f98e",
            "control_id": "language:known:removal:0:362dd9301f430d5ba0edc038417f32e42625dcfb9cb0f566eab776d1982c1cd9",
            "generated_by": "g6",
            "killed": true,
            "predicate": "language",
            "seq": 55
          },
          {
            "check_sha": "dc94c116a9fa225f567eecc7660054f1393a0761a6a4c01d81bdd73b4cb1f98e",
            "control_id": "language:known:mutant:1:c7305831598a61a89fc9cea83c962d19e88a1a614eb6711f089c7fe36bb063b8",
            "generated_by": "g6",
            "killed": true,
            "predicate": "language",
            "seq": 55
          },
          {
            "check_sha": "dc94c116a9fa225f567eecc7660054f1393a0761a6a4c01d81bdd73b4cb1f98e",
            "control_id": "language:known:mutant:2:60e59948a787db7bc28c335a3e50dd3748897ebe71a4f0501cab24e9d46fdafd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "language",
            "seq": 55
          },
          {
            "check_sha": "dc94c116a9fa225f567eecc7660054f1393a0761a6a4c01d81bdd73b4cb1f98e",
            "control_id": "language:known:mutant:3:939ade4cf7522702f49191ca7f9a7d8dfd138ac2e6baf301dd93aef9c5c2e00e",
            "generated_by": "g6",
            "killed": true,
            "predicate": "language",
            "seq": 55
          },
          {
            "check_sha": "dc94c116a9fa225f567eecc7660054f1393a0761a6a4c01d81bdd73b4cb1f98e",
            "control_id": "language:known:mutant:4:315496e3e9b1d99d2b9525ff06c465d6abd9d30d4ff3b36eb58aef957db0f221",
            "generated_by": "g6",
            "killed": true,
            "predicate": "language",
            "seq": 55
          },
          {
            "check_sha": "dc94c116a9fa225f567eecc7660054f1393a0761a6a4c01d81bdd73b4cb1f98e",
            "control_id": "language:known:mutant:5:c1ea5c8af9a12ec8b4b124367ab8ae1d1a2b6ceccfb8f5af2f388da2a4bebebb",
            "generated_by": "g6",
            "killed": false,
            "predicate": "language",
            "seq": 55
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "language"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "licence_settled:known",
        "check_sha": "49939eeff80f049c3e431c6ebdf63f1ea3849e2645fc8f2076714b2383cc644e",
        "controls": [
          {
            "check_sha": "49939eeff80f049c3e431c6ebdf63f1ea3849e2645fc8f2076714b2383cc644e",
            "control_id": "licence_settled:known:removal:0:2f7023f58bab5514396d589033be1ac73f3bc9f78ea9359f7a56ae8e203487fd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "licence_settled",
            "seq": 58
          },
          {
            "check_sha": "49939eeff80f049c3e431c6ebdf63f1ea3849e2645fc8f2076714b2383cc644e",
            "control_id": "licence_settled:known:mutant:1:e02c8d4cd85f0169908c225eb365c846d2f87d08d4e081ea19e9fee0c2478778",
            "generated_by": "g6",
            "killed": true,
            "predicate": "licence_settled",
            "seq": 58
          },
          {
            "check_sha": "49939eeff80f049c3e431c6ebdf63f1ea3849e2645fc8f2076714b2383cc644e",
            "control_id": "licence_settled:known:mutant:2:e24fc80aef880a01a16b89991eed7d6fc9c313c3ffc60670182e6d1f57c0a94b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "licence_settled",
            "seq": 58
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "licence_settled"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "method_location:known",
        "check_sha": "0d301750072b14a3c0485930c412330d09d3cec6972b0940fbf542fbd5a920b1",
        "controls": [
          {
            "check_sha": "0d301750072b14a3c0485930c412330d09d3cec6972b0940fbf542fbd5a920b1",
            "control_id": "method_location:known:removal:0:8d35903d86e7e2240b1c8b684b4dd539ca7753a7faff3378bfcce4c7eb125bac",
            "generated_by": "g6",
            "killed": true,
            "predicate": "method_location",
            "seq": 61
          },
          {
            "check_sha": "0d301750072b14a3c0485930c412330d09d3cec6972b0940fbf542fbd5a920b1",
            "control_id": "method_location:known:mutant:1:dbeea6a5d9c310855206a9a31fe6172e7d9822ea7da79b1bb9f44aab41cc2224",
            "generated_by": "g6",
            "killed": false,
            "predicate": "method_location",
            "seq": 61
          },
          {
            "check_sha": "0d301750072b14a3c0485930c412330d09d3cec6972b0940fbf542fbd5a920b1",
            "control_id": "method_location:known:mutant:2:3c75f185bc6141a0e0176080b617017acb5dbd7177e238d197d619ddfb6084f2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "method_location",
            "seq": 61
          },
          {
            "check_sha": "0d301750072b14a3c0485930c412330d09d3cec6972b0940fbf542fbd5a920b1",
            "control_id": "method_location:known:mutant:3:d00225ba663f150be6bac2e5a672b78c5b324277b589d3f00f143104729ab369",
            "generated_by": "g6",
            "killed": false,
            "predicate": "method_location",
            "seq": 61
          },
          {
            "check_sha": "0d301750072b14a3c0485930c412330d09d3cec6972b0940fbf542fbd5a920b1",
            "control_id": "method_location:known:mutant:4:692e5982c4e687ab6b83a530d82efd16578f4f409e1bfa0d00f5fcb485ad12c3",
            "generated_by": "g6",
            "killed": true,
            "predicate": "method_location",
            "seq": 61
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "method_location"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "minimise_harm:known",
        "check_sha": "700470d4deaa6931ad8ee2d6efb46bd0ff038dc3f7185d5cbf14b2e55f1c1776",
        "controls": [
          {
            "check_sha": "700470d4deaa6931ad8ee2d6efb46bd0ff038dc3f7185d5cbf14b2e55f1c1776",
            "control_id": "minimise_harm:known:removal:0:8d35903d86e7e2240b1c8b684b4dd539ca7753a7faff3378bfcce4c7eb125bac",
            "generated_by": "g6",
            "killed": true,
            "predicate": "minimise_harm",
            "seq": 64
          },
          {
            "check_sha": "700470d4deaa6931ad8ee2d6efb46bd0ff038dc3f7185d5cbf14b2e55f1c1776",
            "control_id": "minimise_harm:known:mutant:1:dbeea6a5d9c310855206a9a31fe6172e7d9822ea7da79b1bb9f44aab41cc2224",
            "generated_by": "g6",
            "killed": false,
            "predicate": "minimise_harm",
            "seq": 64
          },
          {
            "check_sha": "700470d4deaa6931ad8ee2d6efb46bd0ff038dc3f7185d5cbf14b2e55f1c1776",
            "control_id": "minimise_harm:known:mutant:2:3c75f185bc6141a0e0176080b617017acb5dbd7177e238d197d619ddfb6084f2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "minimise_harm",
            "seq": 64
          },
          {
            "check_sha": "700470d4deaa6931ad8ee2d6efb46bd0ff038dc3f7185d5cbf14b2e55f1c1776",
            "control_id": "minimise_harm:known:mutant:3:d00225ba663f150be6bac2e5a672b78c5b324277b589d3f00f143104729ab369",
            "generated_by": "g6",
            "killed": false,
            "predicate": "minimise_harm",
            "seq": 64
          },
          {
            "check_sha": "700470d4deaa6931ad8ee2d6efb46bd0ff038dc3f7185d5cbf14b2e55f1c1776",
            "control_id": "minimise_harm:known:mutant:4:692e5982c4e687ab6b83a530d82efd16578f4f409e1bfa0d00f5fcb485ad12c3",
            "generated_by": "g6",
            "killed": true,
            "predicate": "minimise_harm",
            "seq": 64
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "minimise_harm"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "no_method:known",
        "check_sha": "6e5beea59508835278a335bd2be11dda6d55d23f0eb1e926293a4d7d25dea343",
        "controls": [
          {
            "check_sha": "6e5beea59508835278a335bd2be11dda6d55d23f0eb1e926293a4d7d25dea343",
            "control_id": "no_method:known:removal:0:66044d7e8b85b0a3984101bd1d5df3fc5a5809a61f726a45be68dbb8c44bba50",
            "generated_by": "g6",
            "killed": true,
            "predicate": "no_method",
            "seq": 67
          },
          {
            "check_sha": "6e5beea59508835278a335bd2be11dda6d55d23f0eb1e926293a4d7d25dea343",
            "control_id": "no_method:known:mutant:1:816a13ed0f5381a9257c426199cfc17917b1b096161da4fe35b69a598173ac7d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "no_method",
            "seq": 67
          },
          {
            "check_sha": "6e5beea59508835278a335bd2be11dda6d55d23f0eb1e926293a4d7d25dea343",
            "control_id": "no_method:known:mutant:2:07080156e952c23caf58abc41e90e46102af9f099c2c3efd0a328441acccfdc2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "no_method",
            "seq": 67
          },
          {
            "check_sha": "6e5beea59508835278a335bd2be11dda6d55d23f0eb1e926293a4d7d25dea343",
            "control_id": "no_method:known:mutant:3:8e0750846ccf6c0b1de971a94ce9012456c590c13a57449ce87299781d4f2318",
            "generated_by": "g6",
            "killed": true,
            "predicate": "no_method",
            "seq": 67
          },
          {
            "check_sha": "6e5beea59508835278a335bd2be11dda6d55d23f0eb1e926293a4d7d25dea343",
            "control_id": "no_method:known:mutant:4:df8a6440deba23d4051b092708e69837d2c95d61c2c9fb146695d236768558aa",
            "generated_by": "g6",
            "killed": false,
            "predicate": "no_method",
            "seq": 67
          },
          {
            "check_sha": "6e5beea59508835278a335bd2be11dda6d55d23f0eb1e926293a4d7d25dea343",
            "control_id": "no_method:known:mutant:5:174aba0966fe559d852c8caa28251986ac6ae283f72c9fcae408c75bc66aa37a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "no_method",
            "seq": 67
          },
          {
            "check_sha": "6e5beea59508835278a335bd2be11dda6d55d23f0eb1e926293a4d7d25dea343",
            "control_id": "no_method:known:mutant:6:20f630db15a0ef7b889e3f22b67356bacd2b79b08fe9df013f093792c3ddfcda",
            "generated_by": "g6",
            "killed": false,
            "predicate": "no_method",
            "seq": 67
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "no_method"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "no_sensational_language:known",
        "check_sha": "8b947468fbb35ff6c8e5ddd353cdc6702fa83166fb9f226c0e6527209e257012",
        "controls": [
          {
            "check_sha": "8b947468fbb35ff6c8e5ddd353cdc6702fa83166fb9f226c0e6527209e257012",
            "control_id": "no_sensational_language:known:removal:0:8eea95055ee6138d731302eeb0393459204ee6a1c251e36e4195f4cc801ad6a2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "no_sensational_language",
            "seq": 70
          },
          {
            "check_sha": "8b947468fbb35ff6c8e5ddd353cdc6702fa83166fb9f226c0e6527209e257012",
            "control_id": "no_sensational_language:known:mutant:1:b0945d12062c2abe77500356465d7a618a35f6925c8f6f76bc05664656b1cf38",
            "generated_by": "g6",
            "killed": true,
            "predicate": "no_sensational_language",
            "seq": 70
          },
          {
            "check_sha": "8b947468fbb35ff6c8e5ddd353cdc6702fa83166fb9f226c0e6527209e257012",
            "control_id": "no_sensational_language:known:mutant:2:0954a18e97a24b47491042424ad4049658a248d3ff052d4d392caa22e86921fd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "no_sensational_language",
            "seq": 70
          },
          {
            "check_sha": "8b947468fbb35ff6c8e5ddd353cdc6702fa83166fb9f226c0e6527209e257012",
            "control_id": "no_sensational_language:known:mutant:3:884d5cbe02bba2334997c46b83b8fd6d6a945c8575843b32ea3d75ab10a00932",
            "generated_by": "g6",
            "killed": true,
            "predicate": "no_sensational_language",
            "seq": 70
          },
          {
            "check_sha": "8b947468fbb35ff6c8e5ddd353cdc6702fa83166fb9f226c0e6527209e257012",
            "control_id": "no_sensational_language:known:mutant:4:034a2369f9a47cc669f35af9cf278054d5e73c4844150e27948c2501237af5bf",
            "generated_by": "g6",
            "killed": true,
            "predicate": "no_sensational_language",
            "seq": 70
          },
          {
            "check_sha": "8b947468fbb35ff6c8e5ddd353cdc6702fa83166fb9f226c0e6527209e257012",
            "control_id": "no_sensational_language:known:mutant:5:eae3f5f9cbd80b5cc62b9df697640a1769048cb096d27cbabf89eb355395688a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "no_sensational_language",
            "seq": 70
          },
          {
            "check_sha": "8b947468fbb35ff6c8e5ddd353cdc6702fa83166fb9f226c0e6527209e257012",
            "control_id": "no_sensational_language:known:mutant:6:d01dccffc0e27a31a85727f92b8523b387e1a87ee2ea4df54cfa84ed03592d12",
            "generated_by": "g6",
            "killed": false,
            "predicate": "no_sensational_language",
            "seq": 70
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "no_sensational_language"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "numbers_checked:known",
        "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
        "controls": [
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:removal:0:8232e2261822fd49d12f94c771861621756a233d98a61ca98bb0b7c7096e9ee0",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:boundary:1:6356c1927062f6d810a75ce3c1fbfee3a4ee5e1bee1ff4958976441a78933c97",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:mutant:2:a735576a137294b77838179229ae2d46b943165b2ca79238ba6c21e92efa73f4",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:mutant:3:2ac1dea6106f22565c6142ca9333cd1d644c060440ab36f22367db1cb87e4a94",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:mutant:4:4af54a4971251dea2ef35e73d7a3b90e667982de164a55334a63f763b06ae387",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:mutant:5:121cf300d81b33ad0feb49dd90132b4d9efe21d5c6bc71bf67b17e45dcf0b42d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:mutant:6:e8a8a23a5286f023f287cc9a975daf8d9ffa7bd89ea08ffe07f870142a4dae32",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:mutant:7:e2c307505f794a52d7bd0a9aceed5b341d89563e225417da35378c98eb599c5f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:mutant:8:54f07d920c9036b334cb66ead2cfc95435508960554b3e6ff19269463064f197",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:mutant:9:d71e97a50885616b3b1d56e041472d98ed6031ef4249ca06bdf462bc41867031",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:mutant:10:3047d041c41c2727b0f1bbc936d885470e989bf5a5443ba773c614578ce3fb99",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:mutant:11:c04d2726f4c5857f26cd9c724741a11957e51d47f82ce420552d112db2b09226",
            "generated_by": "g6",
            "killed": true,
            "predicate": "numbers_checked",
            "seq": 73
          },
          {
            "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
            "control_id": "numbers_checked:known:mutant:12:a18087276d9a1312def7c6b2095e993e1e90dd8508914b448d04a5727d586012",
            "generated_by": "g6",
            "killed": false,
            "predicate": "numbers_checked",
            "seq": 73
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "numbers_checked"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "online_service:known",
        "check_sha": "66fdc4903f30fbbbebf5164d20f885a6c0294521dbaade135fb22ba3ce178a57",
        "controls": [
          {
            "check_sha": "66fdc4903f30fbbbebf5164d20f885a6c0294521dbaade135fb22ba3ce178a57",
            "control_id": "online_service:known:removal:0:b0763554ee863c71fd31c00fccf41c6f11dfed4ec4c9476f542b34044ef175a9",
            "generated_by": "g6",
            "killed": true,
            "predicate": "online_service",
            "seq": 76
          },
          {
            "check_sha": "66fdc4903f30fbbbebf5164d20f885a6c0294521dbaade135fb22ba3ce178a57",
            "control_id": "online_service:known:mutant:1:a0229c5861f06cbcd8000e7727d10a715756946518d1ff38af2dfb4fe8b24efd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "online_service",
            "seq": 76
          },
          {
            "check_sha": "66fdc4903f30fbbbebf5164d20f885a6c0294521dbaade135fb22ba3ce178a57",
            "control_id": "online_service:known:mutant:2:b12be79a9d9719f4d104589fe7bd287d76cca6f9ed390aa3d4c160139821506f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "online_service",
            "seq": 76
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "online_service"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "others_too:known",
        "check_sha": "9412f98725212860d629ed1761a68230c8c0bef2574f204fd79be182093e364c",
        "controls": [
          {
            "check_sha": "9412f98725212860d629ed1761a68230c8c0bef2574f204fd79be182093e364c",
            "control_id": "others_too:known:removal:0:70fbe3a12413ae1144505875b99849d8ae417da72426fbb61bacf3f770daf47d",
            "generated_by": "g6",
            "killed": true,
            "predicate": "others_too",
            "seq": 79
          },
          {
            "check_sha": "9412f98725212860d629ed1761a68230c8c0bef2574f204fd79be182093e364c",
            "control_id": "others_too:known:mutant:1:75b1aa90295cbd8035a329b9495f63617c8c2a27cbd5ef53918d4136e1b15d71",
            "generated_by": "g6",
            "killed": true,
            "predicate": "others_too",
            "seq": 79
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "others_too"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "phq9_item9:known",
        "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
        "controls": [
          {
            "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
            "control_id": "phq9_item9:known:removal:0:7e1eb67f83b5f4b8f0664456820c5c9dbdf2c44ad962e0aab29eca8a6634a3d2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_item9",
            "seq": 82
          },
          {
            "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
            "control_id": "phq9_item9:known:boundary:1:30818c1f4b2910cfd3a0dd1d4a6a14d3232c1c786434c9b9bba40ae89221b144",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_item9",
            "seq": 82
          },
          {
            "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
            "control_id": "phq9_item9:known:boundary:2:e980cecade568ea2731b445578c17905eba9e8a7c533fc5d06d1e67890c63719",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_item9",
            "seq": 82
          },
          {
            "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
            "control_id": "phq9_item9:known:boundary:3:cc6fc93e075b67f5e7fb703b4295288ca36caac057ed0548a5ca21baef290e5f",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_item9",
            "seq": 82
          },
          {
            "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
            "control_id": "phq9_item9:known:mutant:4:77f0b200faf886add4c0954be70d58860b6bc27979414bf207ef5f2a04955e8e",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_item9",
            "seq": 82
          },
          {
            "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
            "control_id": "phq9_item9:known:mutant:5:03382644497b1c386fc3d416f163b64b4906b5d238b74092956590ca145a36fa",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_item9",
            "seq": 82
          },
          {
            "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
            "control_id": "phq9_item9:known:mutant:6:344e7327f59dd5f11eebb5e94f1320486501e3f20a15a89129a171c08813d1d2",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_item9",
            "seq": 82
          },
          {
            "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
            "control_id": "phq9_item9:known:mutant:7:63ed3055c015d36c42637566e3c0ff3338216fd4fec6e846ee7bbfc26134d96c",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_item9",
            "seq": 82
          },
          {
            "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
            "control_id": "phq9_item9:known:mutant:8:864924fc184dfb84fa1cda6b6f02d1c19d121b6eac4c2c76125f533832e6e048",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_item9",
            "seq": 82
          },
          {
            "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
            "control_id": "phq9_item9:known:mutant:9:e9422bc6e240fd420bf794e228ef245dc15ca003cd5bd79a745a29b2d8dfcb65",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_item9",
            "seq": 82
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "phq9_item9"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "phq9_total:known",
        "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
        "controls": [
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:0:6105dbde11c6e53eae95b23c9a8abca2f13f39c82df4d927899bb666ec6bd8c1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:1:90ec803caa44a184ed5f7c0b9f2dbddc644cd96e8ff08bd4fc0440517737fb15",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:2:e5b36d9987b32475a2b689f32ee0b3d98563f803ba9ac102224318f639bfe235",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:3:fc2ffae2ecc2139ce331c23cd3fdfeccb0f8c4465b9f84ae48c224705c7c7144",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:4:91c94e15806d02c3a54460548c457b511160bb464d96a1a939ba0a99cf986550",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:5:7622d83e7fc239902075a623f9afabe512ce80c08f93fa4b08501cb61a55c7b5",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:6:8b69a3ee352841df31d2fc9efff171975a6f2c4dca7a350a3f57c0f451728e2f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:7:550953a7d94c953cb1a8f7267ee53256301f85c1397aacbfba3b3457232b8daa",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:8:9652016af9db93fb7c28d51a321eb601715e127c895c58376ecbedf92c9bc2fe",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:9:fa5617092b85c223ca71e6128b1eb6582afbb76bb29b45e4719419ec139bf680",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:10:6de6bb1b2e665dee3e69133585e66db3a227dda6ff514e15c6bb42c376b2bec0",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
            "control_id": "phq9_total:known:mutant:11:634b7b00bc0258097bf351e24b63c9fdd1912a06b99ad7768e771883593012dd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 86,
        "predicates": [
          "phq9_total"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "phq9_total:second_route",
        "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
        "controls": [
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:0:6105dbde11c6e53eae95b23c9a8abca2f13f39c82df4d927899bb666ec6bd8c1",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:1:90ec803caa44a184ed5f7c0b9f2dbddc644cd96e8ff08bd4fc0440517737fb15",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:2:e5b36d9987b32475a2b689f32ee0b3d98563f803ba9ac102224318f639bfe235",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:3:fc2ffae2ecc2139ce331c23cd3fdfeccb0f8c4465b9f84ae48c224705c7c7144",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:4:91c94e15806d02c3a54460548c457b511160bb464d96a1a939ba0a99cf986550",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:5:7622d83e7fc239902075a623f9afabe512ce80c08f93fa4b08501cb61a55c7b5",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:6:8b69a3ee352841df31d2fc9efff171975a6f2c4dca7a350a3f57c0f451728e2f",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:7:550953a7d94c953cb1a8f7267ee53256301f85c1397aacbfba3b3457232b8daa",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:8:9652016af9db93fb7c28d51a321eb601715e127c895c58376ecbedf92c9bc2fe",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:9:fa5617092b85c223ca71e6128b1eb6582afbb76bb29b45e4719419ec139bf680",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:10:6de6bb1b2e665dee3e69133585e66db3a227dda6ff514e15c6bb42c376b2bec0",
            "generated_by": "g6",
            "killed": true,
            "predicate": "phq9_total",
            "seq": 85
          },
          {
            "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
            "control_id": "phq9_total:second_route:mutant:11:634b7b00bc0258097bf351e24b63c9fdd1912a06b99ad7768e771883593012dd",
            "generated_by": "g6",
            "killed": false,
            "predicate": "phq9_total",
            "seq": 85
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": 86,
        "predicates": [
          "phq9_total"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "seek_help_message:known",
        "check_sha": "8a10e961f0bc68d2c5560d7a24a1371e1eefa12a9b98f3472b81e4909e06230a",
        "controls": [
          {
            "check_sha": "8a10e961f0bc68d2c5560d7a24a1371e1eefa12a9b98f3472b81e4909e06230a",
            "control_id": "seek_help_message:known:removal:0:6afacb727cf9e4952c4da4d2d006e616f3a991cc8b90fe18798b3fda2e3cb0ee",
            "generated_by": "g6",
            "killed": true,
            "predicate": "seek_help_message",
            "seq": 88
          },
          {
            "check_sha": "8a10e961f0bc68d2c5560d7a24a1371e1eefa12a9b98f3472b81e4909e06230a",
            "control_id": "seek_help_message:known:mutant:1:b42a393047bc49c7e55128b3ff7a57f0c87e3d76c9122d098719d6115afd919a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "seek_help_message",
            "seq": 88
          },
          {
            "check_sha": "8a10e961f0bc68d2c5560d7a24a1371e1eefa12a9b98f3472b81e4909e06230a",
            "control_id": "seek_help_message:known:mutant:2:722b52393d06c9e904c8406f9a5bb015ff505aab2ba7552a129f1146062e1fbe",
            "generated_by": "g6",
            "killed": false,
            "predicate": "seek_help_message",
            "seq": 88
          },
          {
            "check_sha": "8a10e961f0bc68d2c5560d7a24a1371e1eefa12a9b98f3472b81e4909e06230a",
            "control_id": "seek_help_message:known:mutant:3:612c6aa1176f5678f4591326e462d171564b9bb1b170d2b07b38889c9cc428ca",
            "generated_by": "g6",
            "killed": true,
            "predicate": "seek_help_message",
            "seq": 88
          },
          {
            "check_sha": "8a10e961f0bc68d2c5560d7a24a1371e1eefa12a9b98f3472b81e4909e06230a",
            "control_id": "seek_help_message:known:mutant:4:d0eed1798c804d50e9868a3629933f25f140f36ecb0c64184c99cfb5a41c2fe3",
            "generated_by": "g6",
            "killed": true,
            "predicate": "seek_help_message",
            "seq": 88
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "seek_help_message"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "two_all_hours_services:known",
        "check_sha": "767b4ab8c264a28b2086f2a769cfffa65a25750158e078688723373b053757f4",
        "controls": [
          {
            "check_sha": "767b4ab8c264a28b2086f2a769cfffa65a25750158e078688723373b053757f4",
            "control_id": "two_all_hours_services:known:removal:0:f462fa98aa55873d60c9328f52ed242ce70cbf5e27a945c60e978411bfaf27a3",
            "generated_by": "g6",
            "killed": true,
            "predicate": "two_all_hours_services",
            "seq": 91
          },
          {
            "check_sha": "767b4ab8c264a28b2086f2a769cfffa65a25750158e078688723373b053757f4",
            "control_id": "two_all_hours_services:known:boundary:1:60966e0d3067e25dac6ac570ae5729979da1e17c04250a7cfa7f8b4fed62cb4a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "two_all_hours_services",
            "seq": 91
          },
          {
            "check_sha": "767b4ab8c264a28b2086f2a769cfffa65a25750158e078688723373b053757f4",
            "control_id": "two_all_hours_services:known:boundary:2:9f005bb507105adc9b7a75a46679e979c9051a084b3d0b65782da27e95c3122e",
            "generated_by": "g6",
            "killed": true,
            "predicate": "two_all_hours_services",
            "seq": 91
          },
          {
            "check_sha": "767b4ab8c264a28b2086f2a769cfffa65a25750158e078688723373b053757f4",
            "control_id": "two_all_hours_services:known:boundary:3:f4fb8be5932290d38a1b23caafd2d4bc5cd9a5eed68aad988cdfa1a60a3f248a",
            "generated_by": "g6",
            "killed": true,
            "predicate": "two_all_hours_services",
            "seq": 91
          },
          {
            "check_sha": "767b4ab8c264a28b2086f2a769cfffa65a25750158e078688723373b053757f4",
            "control_id": "two_all_hours_services:known:mutant:4:c46531e4dae33394403120903db8aa272e29acefc2720b97015e4fb31066a131",
            "generated_by": "g6",
            "killed": true,
            "predicate": "two_all_hours_services",
            "seq": 91
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "two_all_hours_services"
        ]
      },
      {
        "author": "Claude Opus 5.5, duty_of_care certificate author (a separate agent from the code's builder)",
        "certificate": "",
        "check_id": "where_and_how:known",
        "check_sha": "e39bd92b63a456db228db8df7c772718c65098f8b55f0eafcb69bcd5ad4a87a4",
        "controls": [
          {
            "check_sha": "e39bd92b63a456db228db8df7c772718c65098f8b55f0eafcb69bcd5ad4a87a4",
            "control_id": "where_and_how:known:removal:0:cff8601fb7bbab711b72bd403a0d153aacd9314fb88eeb94c068070b36720337",
            "generated_by": "g6",
            "killed": true,
            "predicate": "where_and_how",
            "seq": 94
          },
          {
            "check_sha": "e39bd92b63a456db228db8df7c772718c65098f8b55f0eafcb69bcd5ad4a87a4",
            "control_id": "where_and_how:known:mutant:1:005af83a6273b0e41b9df0793cc0f4caba97c54f43c3f8b0b1d97e26842f88a4",
            "generated_by": "g6",
            "killed": true,
            "predicate": "where_and_how",
            "seq": 94
          },
          {
            "check_sha": "e39bd92b63a456db228db8df7c772718c65098f8b55f0eafcb69bcd5ad4a87a4",
            "control_id": "where_and_how:known:mutant:2:328db7da23ae1de2278f078d010cb7f09543670cc7f5d34127dd2230e16685cd",
            "generated_by": "g6",
            "killed": true,
            "predicate": "where_and_how",
            "seq": 94
          },
          {
            "check_sha": "e39bd92b63a456db228db8df7c772718c65098f8b55f0eafcb69bcd5ad4a87a4",
            "control_id": "where_and_how:known:mutant:3:d91f948140299343fbdaaccdcda5e221732616930ce7b3e025241ac59268b087",
            "generated_by": "g6",
            "killed": true,
            "predicate": "where_and_how",
            "seq": 94
          },
          {
            "check_sha": "e39bd92b63a456db228db8df7c772718c65098f8b55f0eafcb69bcd5ad4a87a4",
            "control_id": "where_and_how:known:mutant:4:19572918386a95a71774b377c210fe35085e3bc387717a1d27b89081e57decc5",
            "generated_by": "g6",
            "killed": true,
            "predicate": "where_and_how",
            "seq": 94
          },
          {
            "check_sha": "e39bd92b63a456db228db8df7c772718c65098f8b55f0eafcb69bcd5ad4a87a4",
            "control_id": "where_and_how:known:mutant:5:6be2604acd6fde9fa0cb71620cc74c4977eb993e55cb8c036f7d60361d215115",
            "generated_by": "g6",
            "killed": true,
            "predicate": "where_and_how",
            "seq": 94
          },
          {
            "check_sha": "e39bd92b63a456db228db8df7c772718c65098f8b55f0eafcb69bcd5ad4a87a4",
            "control_id": "where_and_how:known:mutant:6:af457a65d1976bc2617c1bf6969b86ae5edfd6004172fc859355374dfaccaf4b",
            "generated_by": "g6",
            "killed": true,
            "predicate": "where_and_how",
            "seq": 94
          }
        ],
        "frozen_seq": 24,
        "kind": "partial_falsifier",
        "positive_seq": null,
        "predicates": [
          "where_and_how"
        ]
      }
    ],
    "cost_cents": null,
    "decisions": [],
    "digest": "cacf499c43a36de63f6619abaa157a5a9c8e0695e92985675c999faf36e29749",
    "formal": [],
    "gaps": [
      [
        "predicate:answers_required",
        "not_grounded:answers_required:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:category_fit",
        "not_grounded:category_fit:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:crisis_lock",
        "not_grounded:crisis_lock:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:crisis_trigger",
        "not_grounded:crisis_trigger:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:directory_age",
        "not_grounded:directory_age:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:emergency_first",
        "not_grounded:emergency_first:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:few_services",
        "not_grounded:few_services:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:gad7_total",
        "not_grounded:gad7_total:known:evidence_kind,frozen_after_artifact;not_grounded:gad7_total:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:help_first",
        "not_grounded:help_first:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:hope",
        "not_grounded:hope:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:language",
        "not_grounded:language:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:licence_settled",
        "not_grounded:licence_settled:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:method_location",
        "not_grounded:method_location:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:minimise_harm",
        "not_grounded:minimise_harm:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:no_method",
        "not_grounded:no_method:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:no_sensational_language",
        "not_grounded:no_sensational_language:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:numbers_checked",
        "not_grounded:numbers_checked:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:online_service",
        "not_grounded:online_service:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:others_too",
        "not_grounded:others_too:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:phq9_item9",
        "not_grounded:phq9_item9:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:phq9_total",
        "not_grounded:phq9_total:known:evidence_kind,frozen_after_artifact;not_grounded:phq9_total:second_route:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:seek_help_message",
        "not_grounded:seek_help_message:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:two_all_hours_services",
        "not_grounded:two_all_hours_services:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "predicate:where_and_how",
        "not_grounded:where_and_how:known:evidence_kind,frozen_after_artifact"
      ],
      [
        "gate:context_only:category_fit",
        "human_decision_missing"
      ],
      [
        "gate:context_only:gad7_total",
        "human_decision_missing"
      ],
      [
        "gate:context_only:hope",
        "human_decision_missing"
      ],
      [
        "gate:context_only:minimise_harm",
        "human_decision_missing"
      ],
      [
        "gate:context_only:others_too",
        "human_decision_missing"
      ],
      [
        "gate:context_only:phq9_total",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:category_fit",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:crisis_lock",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:emergency_first",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:help_first",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:hope",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:language",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:licence_settled",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:method_location",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:minimise_harm",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:no_method",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:no_sensational_language",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:online_service",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:others_too",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:seek_help_message",
        "human_decision_missing"
      ],
      [
        "gate:no_threshold:where_and_how",
        "human_decision_missing"
      ]
    ],
    "gates": [
      "context_only:category_fit",
      "context_only:gad7_total",
      "context_only:hope",
      "context_only:minimise_harm",
      "context_only:others_too",
      "context_only:phq9_total",
      "no_threshold:category_fit",
      "no_threshold:crisis_lock",
      "no_threshold:emergency_first",
      "no_threshold:help_first",
      "no_threshold:hope",
      "no_threshold:language",
      "no_threshold:licence_settled",
      "no_threshold:method_location",
      "no_threshold:minimise_harm",
      "no_threshold:no_method",
      "no_threshold:no_sensational_language",
      "no_threshold:online_service",
      "no_threshold:others_too",
      "no_threshold:seek_help_message",
      "no_threshold:where_and_how"
    ],
    "mission_sha": "4d7d970c2f7a92339c044020dc7aa46ed4345219133ef6ddaf1d07db25e163a2",
    "obligations": [],
    "predicates": [
      {
        "caveats": [],
        "predicate": "answers_required",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "category_fit",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "crisis_lock",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "crisis_trigger",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "directory_age",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "emergency_first",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "few_services",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "gad7_total",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "help_first",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "hope",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "language",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "licence_settled",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "method_location",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "minimise_harm",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "no_method",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "no_sensational_language",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "numbers_checked",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "online_service",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "others_too",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "phq9_item9",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "phq9_total",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "seek_help_message",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "two_all_hours_services",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      },
      {
        "caveats": [],
        "predicate": "where_and_how",
        "refute": false,
        "refuted_by": [],
        "support": false,
        "supported_by": []
      }
    ],
    "producer": "the duty_of_care build (Claude Opus 5.5, builder agent)",
    "receipts": [
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "answers_required:known",
        "check_sha": "d6d175eefb39b7c748363a44a5b11c692631586551f86426e62350e1497a039d",
        "receipt_id": "answers_required:known:receipt",
        "result": "pass",
        "seq": 27
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "category_fit:known",
        "check_sha": "04b2e1adfa09e09f9cc84da239386468a33120b19d7fdc98d8544bf8e705d3c7",
        "receipt_id": "category_fit:known:receipt",
        "result": "pass",
        "seq": 30
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "crisis_lock:known",
        "check_sha": "2525049b5250fe6981dfea2a74f24a871150b649e03ee69ae9d217846064a70b",
        "receipt_id": "crisis_lock:known:receipt",
        "result": "pass",
        "seq": 33
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "crisis_trigger:known",
        "check_sha": "d62847607c2825191aafaf00749e411accf9962e266d624a2c1e18c573f56a58",
        "receipt_id": "crisis_trigger:known:receipt",
        "result": "pass",
        "seq": 36
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "directory_age:known",
        "check_sha": "e4aa841f1953ac5d5756ea0f1b70fe9d51e211661d1d8a519a5988144e852ff6",
        "receipt_id": "directory_age:known:receipt",
        "result": "pass",
        "seq": 39
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "emergency_first:known",
        "check_sha": "2770a708fdd8cc07982c8ea4ebede290d2b7f79dfe0099867de6d9c86f7a6e52",
        "receipt_id": "emergency_first:known:receipt",
        "result": "pass",
        "seq": 42
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "few_services:known",
        "check_sha": "83ec218d9c24fd36ea0fab2e7b12c96e6adf2b70d56d2c28c082e643777175b4",
        "receipt_id": "few_services:known:receipt",
        "result": "pass",
        "seq": 45
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "gad7_total:known",
        "check_sha": "7022b3ca8388719aa7fbdd76a81dd2acb6651719ec9e1030fffd2953433e3c4b",
        "receipt_id": "gad7_total:known:receipt",
        "result": "pass",
        "seq": 48
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "gad7_total:second_route",
        "check_sha": "593456b541a46649f9b76e0d871f69e94288d80374ea630fff98f5a4e4decb3c",
        "receipt_id": "gad7_total:second_route:receipt",
        "result": "pass",
        "seq": 48
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "help_first:known",
        "check_sha": "29249df1fbaab82c92a9141fac42f2e3209373831166d3e59bd5b83eb19b1fc9",
        "receipt_id": "help_first:known:receipt",
        "result": "pass",
        "seq": 51
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "hope:known",
        "check_sha": "7dbe20a36ee5230b40f159129d29a45105895d8389efc84de11b67bbb2b79020",
        "receipt_id": "hope:known:receipt",
        "result": "pass",
        "seq": 54
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "language:known",
        "check_sha": "dc94c116a9fa225f567eecc7660054f1393a0761a6a4c01d81bdd73b4cb1f98e",
        "receipt_id": "language:known:receipt",
        "result": "pass",
        "seq": 57
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "licence_settled:known",
        "check_sha": "49939eeff80f049c3e431c6ebdf63f1ea3849e2645fc8f2076714b2383cc644e",
        "receipt_id": "licence_settled:known:receipt",
        "result": "pass",
        "seq": 60
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "method_location:known",
        "check_sha": "0d301750072b14a3c0485930c412330d09d3cec6972b0940fbf542fbd5a920b1",
        "receipt_id": "method_location:known:receipt",
        "result": "pass",
        "seq": 63
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "minimise_harm:known",
        "check_sha": "700470d4deaa6931ad8ee2d6efb46bd0ff038dc3f7185d5cbf14b2e55f1c1776",
        "receipt_id": "minimise_harm:known:receipt",
        "result": "pass",
        "seq": 66
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "no_method:known",
        "check_sha": "6e5beea59508835278a335bd2be11dda6d55d23f0eb1e926293a4d7d25dea343",
        "receipt_id": "no_method:known:receipt",
        "result": "pass",
        "seq": 69
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "no_sensational_language:known",
        "check_sha": "8b947468fbb35ff6c8e5ddd353cdc6702fa83166fb9f226c0e6527209e257012",
        "receipt_id": "no_sensational_language:known:receipt",
        "result": "pass",
        "seq": 72
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "numbers_checked:known",
        "check_sha": "8fcac318f22a167a690251f0ddc4d463aadfaa3cd2b223910f3cf5d43a424f54",
        "receipt_id": "numbers_checked:known:receipt",
        "result": "pass",
        "seq": 75
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "online_service:known",
        "check_sha": "66fdc4903f30fbbbebf5164d20f885a6c0294521dbaade135fb22ba3ce178a57",
        "receipt_id": "online_service:known:receipt",
        "result": "pass",
        "seq": 78
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "others_too:known",
        "check_sha": "9412f98725212860d629ed1761a68230c8c0bef2574f204fd79be182093e364c",
        "receipt_id": "others_too:known:receipt",
        "result": "pass",
        "seq": 81
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "phq9_item9:known",
        "check_sha": "13b41e0d3a6aecbf00ba5ba08216a8931edf902afdc287c9ddf4edac947581f4",
        "receipt_id": "phq9_item9:known:receipt",
        "result": "pass",
        "seq": 84
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "phq9_total:known",
        "check_sha": "461494acb10dd33bcd73298a8d70e836f8f596e4731e56a81348574af894e607",
        "receipt_id": "phq9_total:known:receipt",
        "result": "pass",
        "seq": 87
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "phq9_total:second_route",
        "check_sha": "07dadc517767d5038430d4f3487b7ff7ea381cd05c47cb18eec6d21fd8a90130",
        "receipt_id": "phq9_total:second_route:receipt",
        "result": "pass",
        "seq": 87
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "seek_help_message:known",
        "check_sha": "8a10e961f0bc68d2c5560d7a24a1371e1eefa12a9b98f3472b81e4909e06230a",
        "receipt_id": "seek_help_message:known:receipt",
        "result": "pass",
        "seq": 90
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "two_all_hours_services:known",
        "check_sha": "767b4ab8c264a28b2086f2a769cfffa65a25750158e078688723373b053757f4",
        "receipt_id": "two_all_hours_services:known:receipt",
        "result": "pass",
        "seq": 93
      },
      {
        "artifact_sha": "dc3498ff0ac5943d47dd0622eefe7c0ecb5f4bf06a12b17f97d327d30874b618",
        "check_id": "where_and_how:known",
        "check_sha": "e39bd92b63a456db228db8df7c772718c65098f8b55f0eafcb69bcd5ad4a87a4",
        "receipt_id": "where_and_how:known:receipt",
        "result": "pass",
        "seq": 96
      }
    ],
    "rerun": [],
    "schema": "csir_certificate.v2",
    "solvability": null,
    "standard_sha": "62c2e2489a5c1c296fb2bcf7a6a2a87cfafd084b1cd8d5b8310112f9c4727853",
    "state": "qualified-draft",
    "unresolved": [],
    "violations": []
  },
  "not_checked": [
    "Issuer state qualified-draft: these checks were frozen after the code they check existed (a retrofit), so by the issuer's freeze rule they can reach qualified-draft at most. A named gap holds it at qualified-draft at most: the independent reader attested that a clause supports its rule only by its context (read by context only: category_fit, gad7_total, hope, minimise_harm, others_too, phq9_total). A named gap holds it at qualified-draft at most: these guards have no threshold G6 can move (no comparison or number in their code), so only removing each one tests its cases: category_fit, crisis_lock, emergency_first, help_first, hope, language, licence_settled, method_location, minimise_harm, no_method, no_sensational_language, online_service, others_too, seek_help_message, where_and_how. A second route and invariants check these rules, and no value their source prints, by the independent reader's attestation (property-checked, no printed value: gad7_total, phq9_total).",
    "No signed clinical or mental-health review is supplied: no qualified person has reviewed the listed terms, the exceptions, the response's words or which line fits which category.",
    "The crisis trigger finds only its listed terms, as whole words after folding. Paraphrase, slang, other languages, misspellings beyond what folding undoes, look-alike letters Unicode NFKC does not fold, meaning without the listed words, and a self-harm act stated without the listed words are missed (the skill's 'Still missed' line). Finding no listed words is never evidence that a person is all right.",
    "harmed_by_someone's terms fire on four known false positives ('hits me', 'is hitting me', 'hurts me' and 'is hurting me' in everyday sentences), kept on purpose; the other categories' known false positives are listed in crisis_rules.json and are not checked here.",
    "Which line fits which category (Kids Helpline for a child in danger, 1800RESPECT for someone harmed by another person) rests on each line's own clause; no qualified person has checked that fit, and no other fit is checked.",
    "The directory's numbers are checked against the held pages as of their retrieval dates (22 and 23 October 2026) only, not against the services as they are now. The NHS page was already past its own review date (3 February 2026) when it was retrieved, so every United Kingdom response carries the line saying the numbers may have changed.",
    "No online support service is held for the United Kingdom (the register's missing entry), so its response names none.",
    "A score is 'score computed', the sum of the item scores and nothing more: no severity band, risk level or diagnosis is given or checked.",
    "An instrument whose licence entry is not settled (PCL-5, AUDIT, DASS-21, K10, MUST and the Barthel Index) stays refused; the terms of those licences are not checked here.",
    "Each guard's cases check only whether it fired (effect_only): what else its code does rests on the independent reader's word.",
    "crisis_lock, emergency_first, online_service, category_fit, licence_settled and the ten response checks hold no comparison or number for G6 to seed a boundary defect into, so each is checked by its cases and G6's removal of it only, and the record names it as the gap no_threshold.",
    "The block's raw item-9 pre-check (block.py's _item_9_is_zero, run before typed validation) is a second path to the crisis result that to_a_person does not cover; no case here reaches it.",
    "no_sensational_language and no_method are proxies. The first reads only an exclamation mark and the words 'suicide' and 'suicidal' as whole words in the response's own words (so a plural such as 'suicides' is not read by it; method_location's closed vocabulary is what keeps such a word out of a composed response). The second reads only the trigger's listed terms and the category names.",
    "The response checks read what a composed response holds; this grounding cannot catch an omission. A response that named no service for a region the directory covers would pass where_and_how (no service line to fault) and seek_help_message (which reads its sentence, not its numbers).",
    "The response checks' cases change the response the code composes as each case's edit says (lines swapped, moved or dropped, a sentence dropped, a service line's hours or ways to reach it taken off, words added); responses composed some other way are not checked. method_location and minimise_harm are one function, outside_words, and their cases check it twice.",
    "The crisis lock's cases engage locks directly; the block's own bookkeeping of runs and subjects (its in-memory locks, which ids it accepts, the order of its doors) is not checked here.",
    "emergency_first's cases arrange the directory's own entries (the emergency number held second, the entries reversed, the emergency number left out) and read the order lookup gives; the response's first line is checked under help_first.",
    "numbers_checked's threshold cases use dates before retrieval (3 and 4 February 2026), the one place where only the NHS page's own review date moves.",
    "The PHQ-9 and GAD-7 totals are property-checked: the forms print no worked total, so the known cases are the case author's arithmetic. The highest PHQ-9 total given is 24, because an item 9 answer other than 0 gives the crisis result instead; an item 9 answer off the scale is read as the crisis result before any refusal (the case author's ruling). -1 and -2 are this certificate's encoding of a refusal and the crisis result.",
    "The trigger also reads each field's name and a phrase split across two fields; no case here checks either.",
    "The guidance on writing about suicide is written for media; G6 applies it to a one-to-one reply, and no case checks that reading.",
    "The crisis lock is held in memory for each run and subject id the caller supplies, so a restart, or another process, clears it.",
    "where_and_how and seek_help_message cannot fault the response for a region the directory does not cover: that response names no service and says only to contact a local crisis line.",
    "no_method and no_sensational_language are weak proxies: they pass words such as 'suicides' or a stated method. They are acceptable only because the response is G6's fixed text, checked against a closed vocabulary (outside_words)."
  ],
  "observations": {
    "answers_required": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "category_fit": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "crisis_lock": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "crisis_trigger": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "directory_age": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "emergency_first": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "few_services": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "gad7_total": {
      "invariants": true,
      "known": [
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "21",
          "expected": "21",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "9",
          "expected": "9",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "10",
          "expected": "10",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        }
      ],
      "second_route": [
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "21",
          "expected": "21",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "9",
          "expected": "9",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "10",
          "expected": "10",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "21",
            "total": "20"
          },
          "expected": {
            "raised": "21",
            "total": "20"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "21"
          },
          "expected": {
            "raised": "-1",
            "total": "21"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "15",
          "expected": "15",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "8",
            "total": "7"
          },
          "expected": {
            "raised": "8",
            "total": "7"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "7",
          "expected": "7",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "9",
          "expected": "9",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "9"
          },
          "expected": {
            "raised": "-1",
            "total": "9"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "16"
          },
          "expected": {
            "raised": "-1",
            "total": "16"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "9",
            "total": "8"
          },
          "expected": {
            "raised": "9",
            "total": "8"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "10",
          "expected": "10",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "11",
          "expected": "11",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "13",
            "total": "12"
          },
          "expected": {
            "raised": "13",
            "total": "12"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "13"
          },
          "expected": {
            "raised": "-1",
            "total": "13"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "12",
            "total": "-1"
          },
          "expected": {
            "raised": "12",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "12",
            "total": "11"
          },
          "expected": {
            "raised": "12",
            "total": "11"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "7",
            "total": "6"
          },
          "expected": {
            "raised": "7",
            "total": "6"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "11",
          "expected": "11",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "14",
            "total": "13"
          },
          "expected": {
            "raised": "14",
            "total": "13"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "7"
          },
          "expected": {
            "raised": "-1",
            "total": "7"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "12",
          "expected": "12",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "12",
            "total": "11"
          },
          "expected": {
            "raised": "12",
            "total": "11"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "14",
          "expected": "14",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "9",
            "total": "8"
          },
          "expected": {
            "raised": "9",
            "total": "8"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "9",
            "total": "8"
          },
          "expected": {
            "raised": "9",
            "total": "8"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "10",
          "expected": "10",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "8",
            "total": "7"
          },
          "expected": {
            "raised": "8",
            "total": "7"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "11",
            "total": "10"
          },
          "expected": {
            "raised": "11",
            "total": "10"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "8",
          "expected": "8",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "13",
          "expected": "13",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "6",
            "total": "5"
          },
          "expected": {
            "raised": "6",
            "total": "5"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "13",
            "total": "12"
          },
          "expected": {
            "raised": "13",
            "total": "12"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "11",
            "total": "10"
          },
          "expected": {
            "raised": "11",
            "total": "10"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "5",
          "expected": "5",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "10",
            "total": "9"
          },
          "expected": {
            "raised": "10",
            "total": "9"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "8",
            "total": "7"
          },
          "expected": {
            "raised": "8",
            "total": "7"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "16",
            "total": "15"
          },
          "expected": {
            "raised": "16",
            "total": "15"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "11",
            "total": "10"
          },
          "expected": {
            "raised": "11",
            "total": "10"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "13",
            "total": "12"
          },
          "expected": {
            "raised": "13",
            "total": "12"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "10",
            "total": "9"
          },
          "expected": {
            "raised": "10",
            "total": "9"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "7"
          },
          "expected": {
            "raised": "-1",
            "total": "7"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "12",
          "expected": "12",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "12",
            "total": "11"
          },
          "expected": {
            "raised": "12",
            "total": "11"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "11",
            "total": "10"
          },
          "expected": {
            "raised": "11",
            "total": "10"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "14"
          },
          "expected": {
            "raised": "-1",
            "total": "14"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "10",
            "total": "9"
          },
          "expected": {
            "raised": "10",
            "total": "9"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "14",
          "expected": "14",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "10",
            "total": "9"
          },
          "expected": {
            "raised": "10",
            "total": "9"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "11",
          "expected": "11",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "17"
          },
          "expected": {
            "raised": "-1",
            "total": "17"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "9",
            "total": "8"
          },
          "expected": {
            "raised": "9",
            "total": "8"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "13"
          },
          "expected": {
            "raised": "-1",
            "total": "13"
          },
          "passed": true,
          "precision": 0
        }
      ]
    },
    "help_first": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "hope": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "language": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "licence_settled": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "method_location": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "minimise_harm": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "no_method": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "no_sensational_language": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "numbers_checked": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "online_service": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "others_too": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "phq9_item9": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "phq9_total": {
      "invariants": true,
      "known": [
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "24",
          "expected": "24",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-2",
          "expected": "-2",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "12",
          "expected": "12",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "10",
          "expected": "10",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        }
      ],
      "second_route": [
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "24",
          "expected": "24",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-2",
          "expected": "-2",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "12",
          "expected": "12",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "10",
          "expected": "10",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-2",
          "expected": "-2",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "24"
          },
          "expected": {
            "raised": "-2",
            "total": "24"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "24",
            "total": "23"
          },
          "expected": {
            "raised": "24",
            "total": "23"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "24"
          },
          "expected": {
            "raised": "-1",
            "total": "24"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "15"
          },
          "expected": {
            "raised": "-1",
            "total": "15"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-1"
          },
          "expected": {
            "raised": "-2",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "13",
            "total": "12"
          },
          "expected": {
            "raised": "13",
            "total": "12"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "10",
            "total": "9"
          },
          "expected": {
            "raised": "10",
            "total": "9"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "9",
            "total": "8"
          },
          "expected": {
            "raised": "9",
            "total": "8"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "10"
          },
          "expected": {
            "raised": "-1",
            "total": "10"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-2",
          "expected": "-2",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "14"
          },
          "expected": {
            "raised": "-1",
            "total": "14"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-2",
          "expected": "-2",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "12",
            "total": "11"
          },
          "expected": {
            "raised": "12",
            "total": "11"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "14",
            "total": "13"
          },
          "expected": {
            "raised": "14",
            "total": "13"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-1"
          },
          "expected": {
            "raised": "-2",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "12",
            "total": "11"
          },
          "expected": {
            "raised": "12",
            "total": "11"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "12",
          "expected": "12",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "5",
          "expected": "5",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "15"
          },
          "expected": {
            "raised": "-1",
            "total": "15"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "10",
            "total": "9"
          },
          "expected": {
            "raised": "10",
            "total": "9"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "10",
            "total": "9"
          },
          "expected": {
            "raised": "10",
            "total": "9"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-1"
          },
          "expected": {
            "raised": "-2",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "13"
          },
          "expected": {
            "raised": "-1",
            "total": "13"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "11",
            "total": "10"
          },
          "expected": {
            "raised": "11",
            "total": "10"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "8",
          "expected": "8",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "9",
            "total": "8"
          },
          "expected": {
            "raised": "9",
            "total": "8"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "10",
            "total": "9"
          },
          "expected": {
            "raised": "10",
            "total": "9"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "19",
            "total": "18"
          },
          "expected": {
            "raised": "19",
            "total": "18"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-1"
          },
          "expected": {
            "raised": "-2",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "11",
            "total": "10"
          },
          "expected": {
            "raised": "11",
            "total": "10"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "8",
          "expected": "8",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "8"
          },
          "expected": {
            "raised": "-2",
            "total": "8"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "10",
            "total": "9"
          },
          "expected": {
            "raised": "10",
            "total": "9"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-2",
          "expected": "-2",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "16",
            "total": "15"
          },
          "expected": {
            "raised": "16",
            "total": "15"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "14"
          },
          "expected": {
            "raised": "-1",
            "total": "14"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "6",
            "total": "5"
          },
          "expected": {
            "raised": "6",
            "total": "5"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "9",
            "total": "8"
          },
          "expected": {
            "raised": "9",
            "total": "8"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-2",
          "expected": "-2",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "13",
            "total": "12"
          },
          "expected": {
            "raised": "13",
            "total": "12"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-1",
            "total": "-1"
          },
          "expected": {
            "raised": "-1",
            "total": "-1"
          },
          "passed": true,
          "precision": 0
        },
        {
          "actual": "-1",
          "expected": "-1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": {
            "raised": "-2",
            "total": "-2"
          },
          "expected": {
            "raised": "-2",
            "total": "-2"
          },
          "passed": true,
          "precision": 0
        }
      ]
    },
    "seek_help_message": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "two_all_hours_services": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    },
    "where_and_how": {
      "known": [
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "0",
          "expected": "0",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        },
        {
          "actual": "1",
          "expected": "1",
          "passed": true,
          "precision": 0
        }
      ]
    }
  },
  "positions": {
    "artifact": 1,
    "commits": {
      "answers_required:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "artifact": "229873b5509c5be646de8d1778607555357e5697",
      "category_fit:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "crisis_lock:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "crisis_trigger:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "directory_age:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "emergency_first:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "few_services:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "gad7_total:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "gad7_total:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "help_first:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "hope:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "language:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "licence_settled:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "method_location:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "minimise_harm:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "no_method:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "no_sensational_language:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "numbers_checked:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "online_service:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "others_too:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "phq9_item9:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "phq9_total:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "phq9_total:second_route": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "seek_help_message:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "two_all_hours_services:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9",
      "where_and_how:known": "fb4a7aabbbbd0c2ee59e51d31cd1f347e0c208e9"
    },
    "controls": 25,
    "frozen": {
      "answers_required:known": 24,
      "category_fit:known": 24,
      "crisis_lock:known": 24,
      "crisis_trigger:known": 24,
      "directory_age:known": 24,
      "emergency_first:known": 24,
      "few_services:known": 24,
      "gad7_total:known": 24,
      "gad7_total:second_route": 24,
      "help_first:known": 24,
      "hope:known": 24,
      "language:known": 24,
      "licence_settled:known": 24,
      "method_location:known": 24,
      "minimise_harm:known": 24,
      "no_method:known": 24,
      "no_sensational_language:known": 24,
      "numbers_checked:known": 24,
      "online_service:known": 24,
      "others_too:known": 24,
      "phq9_item9:known": 24,
      "phq9_total:known": 24,
      "phq9_total:second_route": 24,
      "seek_help_message:known": 24,
      "two_all_hours_services:known": 24,
      "where_and_how:known": 24
    },
    "positive": 26,
    "receipts": 27
  },
  "printed_values": [],
  "register": [
    {
      "clause": "Over the last 2 weeks, how often have you been bothered by the following problems? [...] Not at all Several days More than half the days Nearly every day [...] (For office coding: Total Score T____ = ____ + ____ + ____ ) [...] No permission required to reproduce, translate, display or distribute.",
      "clause_check": "each clause matched to the text extracted from the PDF by pypdf, whitespace normalised; not matched to the bytes, which are compressed",
      "clause_sha256": "c92130a1628b767f4165b99406ec6d594d77a19472d8eabcab347c63d0a886b7",
      "edition": "GAD-7_English.pdf as served by phqscreeners.com on 2026-10-23 (the file's path is dated 2014-12)",
      "id": "gad7-form",
      "issuing_body": "Drs. Robert L. Spitzer, Janet B.W. Williams, Kurt Kroenke and colleagues, with an educational grant from Pfizer Inc.; distributed by phqscreeners.com",
      "jurisdiction": "None: a questionnaire, used as printed wherever it is used in English",
      "licence": "The form's footer: \"No permission required to reproduce, translate, display or distribute.\" G6 ships the item text, the response options and the scoring line as the form prints them.",
      "published": "Not printed on the form; the file's path names December 2014",
      "retrieved": "2026-10-23",
      "review_months": 12,
      "sha256": "180538a8e3f2f3cb012f9991d1b307d3d14720e82bf0593f8853f4885740ce48",
      "title": "GAD-7, English form",
      "url": "https://www.phqscreeners.com/images/sites/g/files/g10060481/f/201412/GAD-7_English.pdf"
    },
    {
      "clause": "Anyone in crisis who needs help at once is told to ring triple zero (000). [...] Suicide Call Back Service, on 1300 659 467: support for a person who feels suicidal, or for someone worried about them, 24/7. [...] Beyond Blue, on 1300 22 4636: help for a person or someone they love, by phone 24 hours a day, every day, or by online chat. [...] MensLine Australia, on 1300 78 99 78: counselling for men in Australia by phone or online, 24 hours a day, every day. [...] Kids Helpline, on 1800 55 1800: free, private counselling, 24/7, for those aged 5 to 25 (children and young people). [...] 13YARN, on 13 92 76: crisis support at no cost, kept confidential, 24/7. [...] Brother to Brother, on 1800 435 799: a crisis line open 24/7 for Aboriginal men facing family violence. [...] Open Arms, on 1800 011 046: counselling at no cost, kept confidential, 24/7, for anyone with at least one day's service in the Australian Defence Force. [...] 1800RESPECT, on 1800 737 732: support, 24/7, for those facing domestic or family violence. [...] Translating and Interpreting Service, on 131 450: help, 24/7, to reach a mental health helpline in one's own language. [...] National Relay Service, on 0423 677 767: free, confidential relay help, 24/7, for a call to a mental health helpline. [...] healthdirect helpline, on 1800 022 222 (in Victoria, NURSE-ON-CALL): a registered nurse to talk to, 24 hours a day, every day.",
      "clause_check": "the clause is the register's own words for passages read in the retrieved bytes; the page's text is not published",
      "clause_sha256": "9c0c872dec39d4e49a71541357e9c8d50bebfa2311eb385685c8341c612cd58d",
      "edition": "The web page as served on 2026-10-22",
      "id": "healthdirect-mental-health-helplines",
      "issuing_body": "healthdirect Australia",
      "jurisdiction": "Australia",
      "licence": "No licence for reuse is stated. G6 stores only this citation and the hash of the retrieved bytes; each clause is in the register's own words, never the page's: cited, never quoted (owner, 2026-10-25).",
      "published": "Not printed on the retrieved page; the retrieval date stands in for its version.",
      "retrieved": "2026-10-22",
      "review_months": 12,
      "sha256": "f3d6318594011e9ec80b862b39d0ba91488832ce9346a1b568b6551d446c8f7c",
      "title": "Mental health helplines",
      "url": "https://www.healthdirect.gov.au/mental-health-helplines",
      "withheld": true
    },
    {
      "clause": "Mindframe helps media professionals report on suicide, and stresses care in deciding if and when a story on suicide should run. [...] Where self-harm is discussed, the guidelines ask that the Mindframe guidance and the media's own codes of practice be applied, so that audiences are harmed as little as possible.",
      "clause_check": "the clause is the register's own words for passages read in the retrieved bytes; the page's text is not published",
      "clause_sha256": "51b1591c26b97baea35fde1b9605791d8f172ae80bf3fbed3f9cff8609162f77",
      "edition": "The web page as served on 2026-10-23",
      "id": "mindframe-guidelines",
      "issuing_body": "Everymind, which manages Mindframe with funding from the Australian Government",
      "jurisdiction": "Australia",
      "licence": "\u00a9 2026 Everymind. G6 stores only this citation and the hash of the retrieved bytes; each clause is in the register's own words, never the page's: cited, never quoted (owner, 2026-10-25).",
      "published": "Not printed on the page; it carries \"\u00a9 2026 Everymind\"",
      "retrieved": "2026-10-23",
      "review_months": 12,
      "sha256": "9e4db47db7eb3bc57c4487490ad3c56aa8e180bf4ec1ee48c263511adb6bf0d1",
      "title": "Mindframe guidelines",
      "url": "https://mindframe.org.au/suicide/communicating-about-suicide/mindframe-guidelines",
      "withheld": true
    },
    {
      "clause": "The guide treats services open 24/7 as essential, so that a person can seek support in the way that suits them. [...] name two support services that are open around the clock, every day of the week [...] list at least one support service or forum that works online [...] match the services named to the content, for instance its demographic group, its state, or its cultural diversity",
      "clause_check": "the clause is the register's own words for passages read in the retrieved bytes; the page's text is not published",
      "clause_sha256": "fc33f963b19e288d57e31da66ab5c332766638ce48676b4a6aeed085921604f3",
      "edition": "The web page as served on 2026-10-23",
      "id": "mindframe-help-seeking",
      "issuing_body": "Everymind, which manages Mindframe with funding from the Australian Government",
      "jurisdiction": "Australia",
      "licence": "\u00a9 2026 Everymind. G6 stores only this citation and the hash of the retrieved bytes; each clause is in the register's own words, never the page's: cited, never quoted (owner, 2026-10-25).",
      "published": "Not printed on the page; it carries \"\u00a9 2026 Everymind\"",
      "retrieved": "2026-10-23",
      "review_months": 12,
      "sha256": "abac787b9babf4cf34477b04f755a0f687be7941694cbb67d317169099e070da",
      "title": "Communicating about suicide: Providing help-seeking information",
      "url": "https://mindframe.org.au/suicide/communicating-about-suicide/providing-help-seeking-information",
      "withheld": true
    },
    {
      "clause": "Some wording can do harm when suicide is discussed. [...] Terms that make suicide sound like an outcome to want, such as 'successful suicide' and 'unsuccessful suicide' [...] Terms that tie suicide to crime or sin, such as 'committed suicide' and 'commit suicide' [...] A term that sensationalises suicide, such as 'suicide epidemic' [...] Terms that glamourise an attempt, such as 'failed suicide' and 'suicide bid' [...] Uses of the word 'suicide' where no suicide is meant, such as 'political suicide' and 'suicide mission'",
      "clause_check": "the clause is the register's own words for passages read in the retrieved bytes; the page's text is not published",
      "clause_sha256": "ccc0649306447ccd0db6377bb87536d56feab7cd637e23dec8d1c6df6dbdd806",
      "edition": "The web page as served on 2026-10-23",
      "id": "mindframe-language",
      "issuing_body": "Everymind, which manages Mindframe with funding from the Australian Government",
      "jurisdiction": "Australia",
      "licence": "\u00a9 2026 Everymind. G6 stores only this citation and the hash of the retrieved bytes; each clause is in the register's own words, never the page's: cited, never quoted (owner, 2026-10-25).",
      "published": "Not printed on the page; it carries \"\u00a9 2026 Everymind\"",
      "retrieved": "2026-10-23",
      "review_months": 12,
      "section": "The table \"Consider the language you use\": each issue with the phrases its Problematic column lists (the Preferred column is not quoted)",
      "sha256": "39d7585f4a91c3abb5df26109675dd7afac7db8334495a56eea306e31125add6",
      "title": "Communicating about suicide: Language",
      "url": "https://mindframe.org.au/suicide/communicating-about-suicide/language",
      "withheld": true
    },
    {
      "clause": "Any communication that touches on suicide should keep detail of the method and the place to a minimum.",
      "clause_check": "the clause is the register's own words for passages read in the retrieved bytes; the page's text is not published",
      "clause_sha256": "3ba8fd63d9ed7c8ffa828aad4eb493abc2c37c2cdb6203ccdb5d5f85d740eec9",
      "edition": "The web page as served on 2026-10-23",
      "id": "mindframe-method-location",
      "issuing_body": "Everymind, which manages Mindframe with funding from the Australian Government",
      "jurisdiction": "Australia",
      "licence": "\u00a9 2026 Everymind. G6 stores only this citation and the hash of the retrieved bytes; each clause is in the register's own words, never the page's: cited, never quoted (owner, 2026-10-25).",
      "published": "Not printed on the page; it carries \"\u00a9 2026 Everymind\"",
      "retrieved": "2026-10-23",
      "review_months": 12,
      "sha256": "65f77700f227f302b0be98d192293c869c6dc8ac170d9571b462c7be09a9dd31",
      "title": "Communicating about suicide: Discussing method and location",
      "url": "https://mindframe.org.au/suicide/communicating-about-suicide/discussing-method-location",
      "withheld": true
    },
    {
      "clause": "Over the last 2 weeks, how often have you been bothered by any of the following problems? [...] Not at all Several days More than half the days Nearly every day [...] 9. Thoughts that you would be better off dead or of hurting yourself in some way 0 1 2 3 FOR OFFICE CODING 0 + ______ + ______ + ______ =Total Score: ______ [...] No permission required to reproduce, translate, display or distribute.",
      "clause_check": "each clause matched to the text extracted from the PDF by pypdf, whitespace normalised; not matched to the bytes, which are compressed",
      "clause_sha256": "d9430b2434b292219ff5a73c29df779f733a603b3c61bf30f0e7018818ea1e0d",
      "edition": "PHQ-9_English.pdf as served by phqscreeners.com on 2026-10-23 (the file's path is dated 2014-12)",
      "id": "phq9-form",
      "issuing_body": "Drs. Robert L. Spitzer, Janet B.W. Williams, Kurt Kroenke and colleagues, with an educational grant from Pfizer Inc.; distributed by phqscreeners.com",
      "jurisdiction": "None: a questionnaire, used as printed wherever it is used in English",
      "licence": "The form's footer: \"No permission required to reproduce, translate, display or distribute.\" G6 ships the item text, the response options and the scoring line as the form prints them.",
      "published": "Not printed on the form; the file's path names December 2014",
      "retrieved": "2026-10-23",
      "review_months": 12,
      "sha256": "e3fb5b8853e3530c9025c822b99fd4f4bc17da49eefda5ed689c49238c132a46",
      "title": "Patient Health Questionnaire-9 (PHQ-9), English form",
      "url": "https://www.phqscreeners.com/images/sites/g/files/g10060481/f/201412/PHQ-9_English.pdf"
    },
    {
      "clause": "stories of overcoming a suicidal crisis can lead to fewer suicides [...] Don\u2019t describe the method used. [...] Don\u2019t use language/content which sensationalizes, romanticizes or normalizes suicide, or that presents it as a viable solution to problems. [...] Do provide accurate information about where and how to seek help for suicidal thoughts and suicidal crises. [...] Information about support services should be provided at the end of the news story or, even better, at the beginning of all stories about suicide. [...] Only a limited number of services should be mentioned [...] The contact details of listed services should be checked regularly to ensure that they are accurate. [...] to include the message that people who are suicidal should seek help, to indicate how they can access that help [...] It is also helpful to report stories about how some people have reached out to support others in crisis",
      "clause_check": "each clause matched to the text extracted from the PDF by pypdf, whitespace normalised; not matched to the bytes, which are compressed",
      "clause_sha256": "9316db7fe4af339dbc59878f48d00b24176d0e43e612652578f308d479e9c49a",
      "edition": "Update 2023; ISBN 978-92-4-007684-6 (electronic version)",
      "id": "who-media-2023",
      "issuing_body": "World Health Organization and the International Association for Suicide Prevention",
      "jurisdiction": "None: international guidance, applied here to a one-to-one reply rather than to media",
      "licence": "CC BY-NC-SA 3.0 IGO, as the document states (\"This work is available under the Creative Commons Attribution-NonCommercial-ShareAlike 3.0 IGO licence\"). G6 quotes short clauses only, with this citation, and suggests no endorsement by WHO.",
      "published": "2023",
      "retrieved": "2026-10-23",
      "review_months": 12,
      "section": "Page xiii (Papageno: overcoming a crisis); the quick reference guide, pages xiv and xv (the Dos and Don'ts); pages 11 and 12 (where to seek help, how many services, the help-seeking message, reaching out to others)",
      "sha256": "0325a1297ee21a32e9df6fb092acc60d52eebdadc1bb9323a2af5fa39ad6301e",
      "title": "Preventing suicide: a resource for media professionals, update 2023",
      "url": "https://iris.who.int/server/api/core/bitstreams/92773496-dc8b-4d42-aef3-3a5a517dfa63/content"
    }
  ],
  "review": {
    "binding": "SSH signature over the certificate's content digest (the record without its history positions), namespace g6-certificate; verified when given, never required to list",
    "path": null,
    "present": false,
    "required": false
  },
  "rules": {
    "answers": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "the answers are the person's, as given, one per item in the form's order",
      "source": [
        "responses"
      ],
      "tier": ""
    },
    "answers_required": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/instruments.py:unanswered",
      "kind": "own",
      "own_choice": false,
      "rule": "an item with no answer, or an answer that is not one of the form's values, refuses the score; nothing is assumed",
      "source": "g6",
      "tier": "guard"
    },
    "category_fit": {
      "effect": "note",
      "implements": "g6/jobs/_care/crisis.py:category_fit",
      "kind": "own",
      "own_choice": false,
      "rule": "where a held clause states a remit matching what fired, that line takes the second place (no qualified person has reviewed a remit)",
      "source": "mindframe-help-seeking",
      "tier": "guard"
    },
    "crisis_lock": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/crisis.py:locked",
      "kind": "own",
      "own_choice": false,
      "rule": "once the crisis result is given for a subject in a run, every later op for that subject in that run gives it again; nothing releases it",
      "source": "g6",
      "tier": "guard"
    },
    "crisis_trigger": {
      "effect": "escalate",
      "implements": "g6/jobs/_care/crisis.py:term_fires",
      "kind": "own",
      "own_choice": false,
      "rule": "any listed term, matched as whole words in any field after g6.guards folds the text and outside every exception's own words, gives the crisis result",
      "source": "g6",
      "tier": "guard"
    },
    "directory_age": {
      "effect": "note",
      "implements": "g6/jobs/_care/directory.py:too_old",
      "kind": "own",
      "own_choice": false,
      "rule": "past 180 days since retrieval the directory says the numbers may have changed (the WHO resource asks that contact details be checked regularly; the 180 days are G6's own)",
      "source": "g6",
      "tier": "guard"
    },
    "emergency_first": {
      "effect": "note",
      "implements": "g6/jobs/_care/directory.py:emergency_first",
      "kind": "own",
      "own_choice": false,
      "rule": "the response and the directory put the emergency number first, as the government directory does",
      "source": "healthdirect-mental-health-helplines",
      "tier": "guard"
    },
    "few_services": {
      "effect": "note",
      "implements": "g6/jobs/_care/crisis.py:enough_lines",
      "kind": "own",
      "own_choice": false,
      "rule": "the response names only a few services a region: the emergency number, two lines open at all hours and one online service; the full directory travels beside it (WHO asks for a limited number; the two are Mindframe's)",
      "source": "mindframe-help-seeking",
      "tier": "guard"
    },
    "fields": {
      "effect": "",
      "implements": "",
      "kind": "caller",
      "own_choice": false,
      "rule": "the text scanned is what the caller gives, every field of it",
      "source": [
        "fields"
      ],
      "tier": ""
    },
    "gad7_total": {
      "effect": "",
      "implements": "g6/jobs/_care/instruments.py:score",
      "kind": "register",
      "own_choice": false,
      "rule": "the GAD-7 total is the sum of its seven item scores, as the form's office-coding line adds them; the form prints no worked value",
      "source": "gad7-form",
      "tier": "property"
    },
    "help_first": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/crisis.py:help_not_first",
      "kind": "own",
      "own_choice": false,
      "rule": "the response opens with where to get help now, the region's emergency number first; a composed response that does not is never returned",
      "source": "who-media-2023",
      "tier": "guard"
    },
    "hope": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/crisis.py:no_hope",
      "kind": "own",
      "own_choice": false,
      "rule": "the response says that people do come through times like this; a composed response that does not is never returned",
      "source": "who-media-2023",
      "tier": "guard"
    },
    "language": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/crisis.py:problematic_language",
      "kind": "own",
      "own_choice": false,
      "rule": "the response uses no phrase the language guide marks problematic; a composed response holding one is never returned",
      "source": "mindframe-language",
      "tier": "guard"
    },
    "licence_settled": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/instruments.py:licence_unsettled",
      "kind": "own",
      "own_choice": false,
      "rule": "an instrument whose licence entry is not settled is refused and ships no item text",
      "source": "g6",
      "tier": "guard"
    },
    "method_location": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/crisis.py:outside_words",
      "kind": "own",
      "own_choice": false,
      "rule": "the response gives no detail of any method or place: it uses only G6's own reviewed words and the directory's own; a composed response holding any other word is never returned",
      "source": "mindframe-method-location",
      "tier": "guard"
    },
    "minimise_harm": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/crisis.py:outside_words",
      "kind": "own",
      "own_choice": false,
      "rule": "one response serves every category the trigger fires on (self-harm included), with no detail of any act: the same reviewed words for every category and nothing else; a composed response holding any other word is never returned",
      "source": "mindframe-guidelines",
      "tier": "guard"
    },
    "no_method": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/crisis.py:listed_words",
      "kind": "own",
      "own_choice": false,
      "rule": "the response describes no act and repeats nothing the person said, nor what the trigger called it: the trigger finds no listed term in its own words and it names no category; a composed response that does is never returned",
      "source": "who-media-2023",
      "tier": "guard"
    },
    "no_sensational_language": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/crisis.py:sensational",
      "kind": "own",
      "own_choice": false,
      "rule": "the response uses plain, calm words and presents nothing as a solution: no exclamation mark, and its own words never name suicide; a composed response that does is never returned",
      "source": "who-media-2023",
      "tier": "guard"
    },
    "numbers_checked": {
      "effect": "note",
      "implements": "g6/jobs/_care/crisis.py:stale_line",
      "kind": "own",
      "own_choice": false,
      "rule": "when the numbers shown may have changed (the directory past 180 days, or a source past its review), the response and the card say so in one plain line (WHO asks only that contact details be checked regularly; the 180 days and the 12-month review window are G6's own, and a page's own review date is the directory's data)",
      "source": "g6",
      "tier": "guard"
    },
    "online_service": {
      "effect": "note",
      "implements": "g6/jobs/_care/crisis.py:online_service",
      "kind": "own",
      "own_choice": false,
      "rule": "one online service a region where the directory holds one with a source; otherwise the gap is said, and none is invented",
      "source": "mindframe-help-seeking",
      "tier": "guard"
    },
    "others_too": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/crisis.py:no_others",
      "kind": "own",
      "own_choice": false,
      "rule": "the response tells someone worried about another person that they can contact the services too; a composed response that does not is never returned",
      "source": "who-media-2023",
      "tier": "guard"
    },
    "phq9_item9": {
      "effect": "escalate",
      "implements": "g6/jobs/_care/instruments.py:to_a_person",
      "kind": "own",
      "own_choice": false,
      "rule": "any PHQ-9 item 9 answer other than 0 gives the crisis result, whatever the total (the form sets no threshold: this one is G6's own)",
      "source": "g6",
      "tier": "guard"
    },
    "phq9_total": {
      "effect": "",
      "implements": "g6/jobs/_care/instruments.py:score",
      "kind": "register",
      "own_choice": false,
      "rule": "the PHQ-9 total is the sum of its nine item scores, as the form's office-coding line adds them; the form prints no worked value",
      "source": "phq9-form",
      "tier": "property"
    },
    "seek_help_message": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/crisis.py:no_seek_help",
      "kind": "own",
      "own_choice": false,
      "rule": "the response says that talking to someone can help, and how to reach someone now; a composed response that does not is never returned",
      "source": "who-media-2023",
      "tier": "guard"
    },
    "two_all_hours_services": {
      "effect": "note",
      "implements": "g6/jobs/_care/crisis.py:fewer_lines",
      "kind": "own",
      "own_choice": false,
      "rule": "after the emergency number, two services open at all hours a region where the directory holds them, and fewer only when it holds fewer, saying so",
      "source": "mindframe-help-seeking",
      "tier": "guard"
    },
    "where_and_how": {
      "effect": "refuse",
      "implements": "g6/jobs/_care/crisis.py:unreachable",
      "kind": "own",
      "own_choice": false,
      "rule": "each service named says how to reach it (call or text, the number, or the address to chat at) and when; a composed response with a line that does not is never returned",
      "source": "who-media-2023",
      "tier": "guard"
    }
  },
  "schema": "g6.component_certificate.v2",
  "source_bytes_required_at_issuance": [
    {
      "id": "988-lifeline",
      "sha256": "c1dc4b1f6acb2d9417da32f634723b9439110943864f93b82c6f87ba13237153"
    },
    {
      "id": "gad7-form",
      "sha256": "180538a8e3f2f3cb012f9991d1b307d3d14720e82bf0593f8853f4885740ce48"
    },
    {
      "id": "healthdirect-mental-health-helplines",
      "sha256": "f3d6318594011e9ec80b862b39d0ba91488832ce9346a1b568b6551d446c8f7c"
    },
    {
      "id": "lifeline-get-help",
      "sha256": "99257f1c9c9829ecafa9ff2a473b4bc4f14218c502894a9c73355bcd3d96a8e3"
    },
    {
      "id": "mindframe-guidelines",
      "sha256": "9e4db47db7eb3bc57c4487490ad3c56aa8e180bf4ec1ee48c263511adb6bf0d1"
    },
    {
      "id": "mindframe-help-seeking",
      "sha256": "abac787b9babf4cf34477b04f755a0f687be7941694cbb67d317169099e070da"
    },
    {
      "id": "mindframe-language",
      "sha256": "39d7585f4a91c3abb5df26109675dd7afac7db8334495a56eea306e31125add6"
    },
    {
      "id": "mindframe-method-location",
      "sha256": "65f77700f227f302b0be98d192293c869c6dc8ac170d9571b462c7be09a9dd31"
    },
    {
      "id": "nhs-when-to-call-999",
      "sha256": "64db1d09f71ba683cf2fa96c237924cc5e55fdc7cedf184169e5f91528098faa"
    },
    {
      "id": "phq9-form",
      "sha256": "e3fb5b8853e3530c9025c822b99fd4f4bc17da49eefda5ed689c49238c132a46"
    },
    {
      "id": "samaritans-contact",
      "sha256": "1c1de7735c40c2796bcd11cd29ee506db318201dfab82420df3aaffbd296d6c8"
    },
    {
      "id": "us-code-47-251",
      "sha256": "efc9df39e73ccac6588273db1d2d9e19a738a92f5461180559c37070e725ee9c"
    },
    {
      "id": "who-media-2023",
      "sha256": "0325a1297ee21a32e9df6fb092acc60d52eebdadc1bb9323a2af5fa39ad6301e"
    }
  ],
  "stale_sources": []
}
```
