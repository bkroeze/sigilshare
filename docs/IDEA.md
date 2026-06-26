# Sigilshare app idea

## Base idea

A small-group app intended to help do experimentation with a specific magical technique for the utilization of sigils.

Each "sigil" is created by a user, and "activated" via one or more group participants, one or more times.  Each sigil has a "target", a text description of its intended effect, such as "get 10 new customers by [somedate]"  In addition, each sigil has a visual depiction - a graphic, which has a special relationship with the target.

When activating a sigil, it is important in this magical technique to "break the link" in the activating-user's mind.  There should be no way for a user to track back that Sigil photo #123 refers to Target #xyz.  When the users are "activating", they are presented a single sigil image, with NO ADDITIONAL INFO. Very importantly, it must not state its target.

### Workflows

#### Base user stuff
- User registration, including social login
- Group forming - named groups, all members must approve to add a new member to a group. There should be pages for users to invite and manage approvals for their groups and to make new ones.

#### Primary app features

- Sigil input.  Typically a user will input big sets of Targets, aka "Statements of Intent".  Often, but not always, these will be in groups for a specific named Goal.  It should be easy and fast to add up to dozens at once from a web UI, selecting an existing Target Group or creating a new one for the batch.  It should be possible to attach already done sigil images to these as we go, but this is not the primary workflow.  Instead the primary workflow would be to collect Targets, and then browse them, adding sigils to Targets that don't have them yet.

Note that adding an image to a sigil target should show *that* an image is attached, but never actually show the plaintext target next to the image, including during the confirmation moment.

- Sigil activation

Once a sigil is created, it is ready for "Activation". Once it has been activated at least once by any user, it is never shown again in any activation view for THAT user.

Sigils are activated using their image alone in a full-screen black modal with no other text.  The image should be centered, proportionally contained, and padded by a 20px black fringe.  The user will click on the screen to indicate they have activated it. On confirm, this saves the time date user and place of activation.  The confirmation form should allow for a free-text "note" about the activation.

Sigils are not chosen to be activated, instead they are presented in a special view, the "activation feed".  That feed presents one ready-for-activation Sigil at a time in randomized order with a slight older-is-better weight to the random sort, asking if the user wants to continue until they say no.

Sigils may be shared to Groups.  If they are, then they show up in the activation feed for that user with no note or indication of its external source.

Sigil feeds therefore contain a list of sigils including all ready-for-activation sigils they have created, as well as all ready sigils explicitly shared to their groups.

- Views/Reports

**Leaderboards**
- sigils created
- sigils activate
- sigils success ratio for activated sigils
- time-to-complete by user
- activated-not-complete by user

**Detail Views**
- detail views NEVER show associated images, only whether there is one.
- sigils should be updatable here (not the target text or image), and should include the ability to add notes, as well as to mark it "complete" with a "success/fail/not-applicable" status for the resolution.
  - sigils should be able to be shared to groups from this page as well
  - sigil owners can update a sigil's Target Group from this page; shared viewers can see but not change it.
- Sigils needing Images
  - dashboard shortcuts for nonzero `Awaiting Form` counts and the `Bestow Images` action choose one eligible owner-created sigil needing an image on the server and open that sigil's detail page; if none are eligible, the shortcut falls back to the full needs-images list.
  - dashboard shortcuts for nonzero `Ready to Activate` counts open the activation feed directly.
  - target display preferences for obscuration, title font, and uppercase are shared with detail, attach-image, and image-confirmation views
  - obscuration modes include original text, two randomized obscured-letter modes, and deterministic SHA-256 hash prefixes of 8, 10, or 12 hexadecimal characters
  - selecting a hash mode without an explicit font resets the title font to Default; limited-letter sigil fonts display hash output by translating hex characters to supported letters and removing duplicates
  - detail views also include transient target controls for font size, per-letter muting, letter shuffling, and random per-letter rotation; these do not persist back to the sigil.
- Sigil Tracker - lists by target, by default showing activated but not yet marked complete sigils but allowing filtering and sorting/filtering on dates, status, activation count, Target Group, etc.

**Sigil Fields**
- id
- createdate
- updatedate
- target
- image
- is_robofish  <-- a "ringer" sigil that is important for baselining. At least one of these, if present, should always appear within the first 5 sigils shown in an activation feed.
- target_group: foreign key to a per-user `TargetGroup`; new sigils default to the user's `No Group` Target Group. Bulk input can create a new Target Group, detail pages can change it for owned sigils, and tracker filters use Target Group IDs.
- status: needs-image, ready, activated, complete

Sigil targets are stored in sqlite with a `b64:` base64 prefix as lightweight obscuration, not encryption.  The Django model decodes targets when loading and re-encodes them when saving; the migration encodes existing plaintext rows.

Activations should be many to 1 sigil, and in a separate table.

**Tech Stack**

Django app, write as a re-usable module with a wrapper site loading that module for development.

Custom static CSS for the app shell and display controls; bundled app templates, CSS, and font assets are included as package data for host projects.

django-htmx for primary client/server strategy

sqlite for the DB

Use `just` as the preferred developer command wrapper.  Common entry points include `just sync`, `just run`, `just migrate`, `just makemigrations`, `just test`, `just check`, `just collectstatic`, and `just manage <args>`.
