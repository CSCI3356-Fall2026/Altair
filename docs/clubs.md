# Clubs

Clubs lives at `/clubs/` with My Clubs and Find Clubs tabs. Club pages have About,
Announcements, Events, and Members sections. Each club has one members-only chat room. Interclub collaboration is not implemented.

## Local development

Use the existing virtual environment:

```sh
cd Altair
../venv/bin/python manage.py migrate
../venv/bin/python manage.py runserver
```

Sign in with the existing BC Google flow and complete the student profile. Any
active student using that flow can create a club and becomes its first admin.

To run the relevant application tests (including a forward/reverse data migration):

```sh
cd Altair
../venv/bin/python manage.py test clubs events messaging users --noinput
```

## Existing organization records

The clubs data migration copies existing organization names and profile selections
into clubs and ordinary memberships before removing the old profile relationship.
It does not assign officer titles, grant club management privileges, or verify clubs.

A site administrator should open each migrated club in Django admin and use
**Initial admin** to appoint its first administrator. This field only takes effect
when the club has no admin. Normal title and role changes happen in **Manage club**.
The **OSI verified** field in Django admin is never exposed in student-facing forms.

## Membership and permissions

- Open clubs join immediately. Approval-required clubs create a pending request.
- Requests can be cancelled or declined; declined/cancelled requests can be resubmitted.
- Existing requests stay pending if the club switches to open membership. Applicants
  may cancel their request and join, or a manager can explicitly accept it.
- Members see announcements, the roster, and members-only events.
- All signed-in students see About, leadership, and public events, and can RSVP to
  public events. Members-only events are filtered out of global listings and are
  protected on direct detail and RSVP endpoints.
- Mods manage club details, announcements, events, requests, and lower-ranked members.
- Admins additionally set free-text officer titles, assign permission roles, and
  delete the club with an exact-name confirmation.
- Mods cannot remove mods or admins. Admins can demote another admin first, but no
  action may remove or demote the last admin. The last admin must appoint a successor
  or delete the club before leaving or deleting their account.
- Membership mutations serialize on the club row in a transaction. SQLite uses its
  database write locking; databases supporting row locks use `select_for_update()`.
- Leaving or removal cancels members-only RSVPs and advances eligible waitlisted
  members. Public-event RSVPs remain. Making an event members-only removes ineligible
  RSVPs. Club event management depends on the current role, even for the event creator.

## Profiles and deletion

Profiles and the profile preview derive organizations from memberships. Profile
editing no longer allows students to assert organization membership themselves.
Profile rows link to the club and show its logo and officer title, or Member.

Deleting a club cascades to memberships, requests, announcements, club events, and
those events' RSVPs. Account deletion removes personal events, but preserves club
events and announcements with their former author set to null.

## Club chat

Members open Club chat from a club page or a My Clubs card. Both display personal
unread counts (excluding the member's own messages). All current members can browse
full history, including messages sent before they joined. History loads 50 messages
at a time; the latest page polls every three seconds and catches up in batches.

Chat page, send, poll, and read-acknowledgment endpoints check current membership.
Pending applicants have no access. Leaving or removal revokes access, including on
an open page's next request. Rejoining restores history with a fresh read position.
Messages are plain text, limited to 2,000 characters, with sender names and times.
Failed sends keep the draft. There are no group read receipts. Club admins can pin or unpin any message; moderators
and ordinary members cannot. Pinned messages appear above the room for all members,
including messages outside the current history page, and refresh through polling.

A read cursor on each membership advances through displayed messages only when the
latest chat page is visible and scrolled to the bottom. Polling alone does not mark
messages read. Older tabs cannot move the cursor backwards. Counts on club pages
and My Clubs refresh on page load. Deleted accounts retain messages as Former member;
deleting a club deletes its chat. Apply the clubs 0004 migration before running.
