"""Fill the local database with fake students, clubs, events, listings and messages.

    python manage.py seed_demo           # add demo data (once)
    python manage.py seed_demo --reset   # delete all fake data and seed again
    python manage.py seed_demo --clear   # delete all fake data, no reseed

Every fake account uses an @example.com email, which is how the developer login
on the landing page (users/dev_login.py) and --reset find them. Real accounts and
anything they created are never touched. Interest tags come from the
interest_tags fixture, which is loaded first.
"""
import random
from datetime import timedelta

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from clubs.models import Club, ClubAnnouncement, ClubJoinRequest, ClubMembership, ClubMessage
from events.models import RSVP, Event, SignupSlot
from marketplace.models import Inquiry, Listing
from messaging.models import Connection, Conversation, ListingEvent, Message
from users.dev_login import FAKE_EMAIL_DOMAIN, fake_users
from users.models import InterestTag, User

# username, first, last, class year, major 1, major 2, interests, bio
STUDENTS = [
    ("teststudent", "Test", "Student", 2028, "Computer Science", "Economics",
     ["Computer Science", "Hackathons", "Basketball", "Coffee", "Board Games", "Skiing", "Music Production"],
     "Test account for local development."),
    ("demo_maya", "Maya", "Okafor", 2027, "Biology", "",
     ["Pre-Med", "Biology", "Running", "Volunteering", "Coffee", "Book Club", "Yoga"],
     "Pre-med, marathon in training, always down for a library session."),
    ("demo_liam", "Liam", "Brennan", 2026, "Finance", "",
     ["Finance", "Investment Banking", "Hockey", "Tailgates", "Golf", "Career Networking"],
     "Senior, hockey fanatic, ask me about recruiting."),
    ("demo_sofia", "Sofia", "Ramirez", 2028, "Political Science", "Economics",
     ["Model UN", "Debate", "Public Policy", "Latin American Studies", "Social Dancing", "Travel", "Coffee Chats"],
     "Model UN head delegate. Will talk policy over cortaditos."),
    ("demo_ethan", "Ethan", "Kim", 2029, "Computer Science", "",
     ["Computer Science", "Artificial Intelligence", "Hackathons", "Esports", "Gaming", "Anime", "Late Night Eats"],
     "Freshman CS. Building things at 2am."),
    ("demo_ava", "Ava", "Sullivan", 2027, "English", "",
     ["Literature", "Creative Writing", "Poetry", "Theater", "Book Club", "Thrifting", "Tea"],
     "Writing a novel, slowly. Theater kid forever."),
    ("demo_noah", "Noah", "Patel", 2028, "Mathematics", "Computer Science",
     ["Mathematics", "Data Science", "Chess", "Board Games", "Trivia Nights", "Table Tennis", "Puzzles"],
     "Math + CS. Challenge me to chess."),
    ("demo_grace", "Grace", "Nguyen", 2027, "Nursing", "",
     ["Nursing", "Public Health", "Volunteering", "Baking", "A Cappella", "Bible Study", "Mental Health"],
     "Nursing student, a cappella alto, baker of excessive cookies."),
    ("demo_jack", "Jack", "O'Connor", 2026, "Economics", "",
     ["Economics", "Football", "Tailgates", "Parties", "Game Day", "Fantasy Sports", "Watch Parties"],
     "Never missed a home game."),
    ("demo_olivia", "Olivia", "Chen", 2029, "Neuroscience", "",
     ["Neuroscience", "Research", "Piano", "Orchestra", "Study Groups", "Meditation"],
     "Neuro major, pianist, research assistant in a sleep lab."),
    ("demo_lucas", "Lucas", "Silva", 2028, "Marketing", "",
     ["Marketing", "Entrepreneurship", "Startups", "Photography", "Videography", "Soccer", "Sneakers"],
     "Running a small sneaker resale business out of my dorm."),
    ("demo_emma", "Emma", "Walsh", 2027, "Psychology", "",
     ["Psychology", "Mental Health", "Wellness", "Pilates", "Brunch", "Fashion", "Vintage Fashion"],
     "Psych major, brunch connoisseur."),
    ("demo_daniel", "Daniel", "Adeyemi", 2026, "Philosophy", "Theology",
     ["Philosophy", "Theology", "Ethics", "Campus Ministry", "Retreats", "Interfaith Dialogue", "Podcasts"],
     "Philosophy and theology. I host a podcast about big questions."),
    ("demo_chloe", "Chloe", "Martin", 2028, "Studio Art", "",
     ["Painting", "Drawing", "Pottery", "Art History", "Digital Art", "Thrifting", "Gardening"],
     "Studio art. Selling prints when I need money for clay."),
    ("demo_ryan", "Ryan", "Murphy", 2029, "Undeclared", "",
     ["Skiing", "Snowboarding", "Hiking", "Camping", "Rock Climbing", "Road Trips", "Intramurals"],
     "Mountains every weekend I can get."),
    ("demo_priya", "Priya", "Shah", 2027, "Computer Science", "",
     ["Software Engineering", "Web Development", "UX Design", "Product Management", "Dance", "Cooking"],
     "Full-stack dev, Bollywood dance team."),
    ("demo_marcus", "Marcus", "Johnson", 2026, "Communication", "",
     ["Journalism", "Communications", "Basketball", "Podcasts", "DJing", "Live Music", "Public Speaking"],
     "Sports editor at the paper. DJ on weekends."),
    ("demo_hannah", "Hannah", "Fitzgerald", 2028, "Environmental Studies", "",
     ["Environmental Studies", "Sustainability", "Climate Action", "Hiking", "Vegan Cooking", "Gardening"],
     "Trying to make campus greener, one compost bin at a time."),
    ("demo_owen", "Owen", "Li", 2029, "Physics", "",
     ["Physics", "Astronomy", "Quantum Computing", "Robotics", "Board Games", "Tabletop RPGs"],
     "Physics freshman. Running a weekly tabletop campaign."),
    ("demo_isabella", "Isabella", "Rossi", 2027, "Accounting", "",
     ["Accounting", "Finance", "Volleyball", "Formals", "Travel", "Study Abroad", "Coffee"],
     "Accounting, volleyball, just back from a semester in Rome."),
    ("demo_samuel", "Samuel", "Greene", 2028, "History", "",
     ["History", "Classics", "Debate", "Mock Trial", "Pre-Law", "LSAT Prep", "Rowing"],
     "Pre-law, mock trial, 5am rowing practices."),
]

# name, category, join policy, creator, tags, description, mods, members
CLUBS = [
    ("Eagle Hackers", "academic", "open", "demo_ethan",
     ["Hackathons", "Computer Science", "Software Engineering", "Artificial Intelligence"],
     "Weekly build nights, hackathon teams and the occasional pizza-fueled all-nighter.",
     ["demo_priya"], ["teststudent", "demo_noah", "demo_owen", "demo_lucas"]),
    ("Heights Model UN", "academic", "approval", "demo_sofia",
     ["Model UN", "Debate", "International Relations", "Public Speaking"],
     "Competitive Model UN team. We travel to conferences across the Northeast.",
     ["demo_samuel"], ["demo_isabella", "demo_daniel"]),
    ("Outing Club", "sports", "open", "demo_ryan",
     ["Hiking", "Camping", "Skiing", "Rock Climbing", "Backpacking"],
     "Day hikes, ski trips and gear rentals for anyone who wants to get off campus.",
     ["demo_hannah"], ["teststudent", "demo_maya", "demo_olivia"]),
    ("The Acoustics", "arts", "approval", "demo_grace",
     ["A Cappella", "Singing", "Music"],
     "Co-ed a cappella group. Auditions every September and January.",
     [], ["demo_ava", "demo_olivia"]),
    ("Board Game Society", "other", "open", "demo_noah",
     ["Board Games", "Chess", "Tabletop RPGs", "Game Nights", "Puzzles"],
     "Friday game nights in the library basement. All skill levels welcome.",
     ["demo_owen"], ["teststudent", "demo_ethan", "demo_ava", "demo_jack"]),
    ("Green Campus Coalition", "service", "open", "demo_hannah",
     ["Sustainability", "Climate Action", "Environmental Studies", "Activism"],
     "Composting, clothing swaps and pushing for a greener BC.",
     [], ["demo_chloe", "demo_emma"]),
    ("Campus Ministry Retreat Team", "faith", "approval", "demo_daniel",
     ["Campus Ministry", "Retreats", "Bible Study", "Interfaith Dialogue"],
     "We plan and lead weekend retreats for every class year.",
     ["demo_grace"], ["demo_maya"]),
    ("Club Volleyball", "sports", "approval", "demo_isabella",
     ["Volleyball", "Club Sports"],
     "Competitive co-ed club volleyball. Tryouts in the fall.",
     [], ["demo_emma", "demo_marcus"]),
]

# title, category, host, club name or None, days from now, hour, location, capacity, visibility, tags, slots
EVENTS = [
    ("Fall Hack Night", "academic", "demo_ethan", "Eagle Hackers", 3, 19, "Fulton 511", 40, "public",
     ["Hackathons", "Computer Science"], ["Pizza", "Extension cords"]),
    ("Intro to Machine Learning Workshop", "academic", "demo_priya", "Eagle Hackers", 9, 18, "Higgins 300", 60,
     "public", ["Artificial Intelligence", "Data Science"], []),
    ("Blue Hills Day Hike", "sports", "demo_ryan", "Outing Club", 5, 9, "Meet at the Mods", 15, "members",
     ["Hiking"], ["Car (seats 4)", "Car (seats 4)", "First aid kit"]),
    ("Board Game Friday", "club", "demo_noah", "Board Game Society", 2, 20, "O'Neill Library basement", None,
     "public", ["Board Games", "Game Nights"], ["Snacks", "Catan"]),
    ("Pregame Tailgate vs. Syracuse", "tailgate", "demo_jack", None, 4, 11, "Shea Field lot", 50, "public",
     ["Tailgates", "Football", "Game Day"], ["Grill", "Cooler", "Speaker"]),
    ("Acoustics Fall Concert", "club", "demo_grace", "The Acoustics", 12, 19, "Robsham Theater", 200, "public",
     ["A Cappella", "Live Music"], []),
    ("Model UN Practice Committee", "academic", "demo_sofia", "Heights Model UN", 6, 18, "Stokes 195S", 30,
     "members", ["Model UN"], []),
    ("Clothing Swap", "other", "demo_hannah", "Green Campus Coalition", 8, 13, "Corcoran Commons", None, "public",
     ["Sustainability", "Thrifting"], ["Clothing racks", "Hangers"]),
    ("Senior Week Planning Meetup", "party", "demo_liam", None, 7, 21, "Mod 23A", 25, "class_years",
     ["Parties"], []),
    ("Freshman Retreat Info Session", "faith", "demo_daniel", "Campus Ministry Retreat Team", 10, 17,
     "McElroy 117", 80, "class_years", ["Retreats", "Campus Ministry"], []),
    ("Open Volleyball", "sports", "demo_isabella", "Club Volleyball", 1, 20, "Plex courts", 24, "public",
     ["Volleyball"], ["Ball pump"]),
    ("Poetry Open Mic", "other", "demo_ava", None, -3, 20, "Hillside Cafe", None, "public",
     ["Poetry", "Open Mic Nights"], []),
]
CLASS_YEAR_EVENTS = {"Senior Week Planning Meetup": "2026", "Freshman Retreat Info Session": "2029"}

# seller, title, price, category, condition, tags, description
LISTINGS = [
    ("demo_liam", "TI-84 Plus CE", 60, "calculators", "like_new", "Calculator,Math",
     "Used for one semester of stats. Comes with charging cable."),
    ("demo_maya", "Campbell Biology (12th ed.)", 45, "textbooks", "good", "Biology,Textbook",
     "Some highlighting in the first few chapters, otherwise clean."),
    ("demo_ethan", "Mechanical keyboard", 55, "computer_accessories", "like_new", "Keyboard,Gaming",
     "Brown switches, RGB. Upgraded so selling this one."),
    ("demo_lucas", "Jordan 1 Mid, size 10", 90, "shoes", "good", "Sneakers,Fashion",
     "Worn a handful of times. Box included."),
    ("demo_ryan", "Burton snowboard + bindings", 180, "winter_sports", "good", "Snowboarding,Skiing",
     "154cm, good for beginners and intermediates."),
    ("demo_chloe", "Hand-thrown mug set (4)", 30, "kitchen", "new", "Pottery,Handmade",
     "Made these in the ceramics studio. Dishwasher safe."),
    ("demo_jack", "Mini fridge", 70, "appliances", "good", "Dorm",
     "3.1 cu ft, works perfectly. Pick up from Walsh."),
    ("demo_emma", "Vintage denim jacket", 35, "clothing", "good", "Vintage Fashion,Thrifting",
     "Size M, 90s Levi's."),
    ("demo_owen", "Telescope (70mm refractor)", 85, "other", "like_new", "Astronomy",
     "Great for the moon and planets. Tripod included."),
    ("demo_marcus", "DJ controller", 150, "audio", "good", "DJing,Music Production",
     "2-channel controller, works with free software."),
    ("demo_hannah", "Pothos and snake plant", 15, "plants", "good", "Gardening,Plants",
     "Both healthy, pots included."),
    ("demo_olivia", "Digital piano (61 keys)", 120, "instruments", "good", "Piano,Music",
     "Weighted keys, comes with stand and pedal."),
    ("demo_isabella", "Carry-on suitcase", 40, "travel", "like_new", "Travel,Study Abroad",
     "Spinner wheels, used on one trip."),
    ("demo_samuel", "LSAT prep books bundle", 50, "books", "good", "LSAT Prep,Pre-Law",
     "Three prep books, minimal writing."),
    ("demo_grace", "Twin XL bedding set", 25, "bedding", "like_new", "Dorm",
     "Sheets, comforter and two pillowcases."),
    ("demo_noah", "Catan + Seafarers expansion", 35, "board_games", "good", "Board Games",
     "All pieces included."),
]

# pairs that are friends (accepted connections), as usernames
FRIENDS = [
    ("teststudent", "demo_ethan"), ("teststudent", "demo_noah"), ("teststudent", "demo_ryan"),
    ("teststudent", "demo_priya"), ("demo_maya", "demo_grace"), ("demo_maya", "demo_olivia"),
    ("demo_liam", "demo_jack"), ("demo_liam", "demo_isabella"), ("demo_sofia", "demo_samuel"),
    ("demo_sofia", "demo_isabella"), ("demo_ethan", "demo_priya"), ("demo_ethan", "demo_owen"),
    ("demo_ava", "demo_chloe"), ("demo_noah", "demo_owen"), ("demo_jack", "demo_marcus"),
    ("demo_emma", "demo_chloe"), ("demo_daniel", "demo_grace"), ("demo_ryan", "demo_hannah"),
    ("demo_lucas", "demo_marcus"), ("demo_samuel", "demo_daniel"),
]
# requests waiting on the receiver, so the "connection requests" UI has something to show
PENDING = [("demo_sofia", "teststudent"), ("demo_lucas", "teststudent"), ("teststudent", "demo_ava")]

CHATS = {
    ("teststudent", "demo_ethan"): [
        ("demo_ethan", "you coming to hack night thursday?"),
        ("teststudent", "yeah I'll be there, what are we building"),
        ("demo_ethan", "thinking a dining hall wait time tracker"),
        ("teststudent", "lol that's actually useful, I'm in"),
    ],
    ("teststudent", "demo_ryan"): [
        ("demo_ryan", "Blue Hills hike this weekend, want a spot in my car?"),
        ("teststudent", "Yes please! What time are we leaving?"),
        ("demo_ryan", "9am from the Mods"),
    ],
    ("demo_maya", "demo_grace"): [
        ("demo_maya", "orgo study group tonight?"),
        ("demo_grace", "can't, rehearsal. tomorrow?"),
        ("demo_maya", "tomorrow works"),
    ],
    ("demo_liam", "demo_jack"): [
        ("demo_jack", "tailgate saturday, you bringing the grill?"),
        ("demo_liam", "obviously"),
    ],
}

CLUB_CHAT = {
    "Eagle Hackers": [
        ("demo_ethan", "Hack night Thursday, Fulton 511. Bring ideas!"),
        ("demo_noah", "I'll bring the extension cords this time"),
        ("teststudent", "Count me in"),
        ("demo_priya", "ML workshop slides are going up on the drive tonight"),
    ],
    "Board Game Society": [
        ("demo_noah", "Who has the Catan expansion?"),
        ("demo_owen", "I do, bringing it Friday"),
        ("demo_jack", "first time coming, anything I should know?"),
        ("demo_noah", "nope, just show up!"),
    ],
    "Outing Club": [
        ("demo_ryan", "Ski trip sign-ups open next week"),
        ("demo_hannah", "Reminder: rentals have to be returned by Sunday night"),
    ],
}

ANNOUNCEMENTS = {
    "Eagle Hackers": ("HackBC registration is open", "Teams of up to four. Sign up by the end of the month."),
    "Outing Club": ("Winter gear drive", "Drop off old jackets and boots in the club locker."),
    "Heights Model UN": ("Conference roster posted", "Check your email for committee assignments."),
}

# (buyer, listing title, follow-up messages after the automatic "Asking about" message)
INQUIRIES = [
    ("teststudent", "TI-84 Plus CE", [("teststudent", "Is this still available?"),
                                      ("demo_liam", "Yep! Can meet at the Rat tomorrow")]),
    ("demo_ethan", "DJ controller", [("demo_ethan", "Would you take $130?")]),
    ("demo_hannah", "Mini fridge", []),
]


class Command(BaseCommand):
    help = "Create fake @example.com students with clubs, events, listings and messages for local testing."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true",
                            help="Delete every @example.com user and the data they created, then seed again.")
        parser.add_argument("--clear", action="store_true",
                            help="Delete every @example.com user and the data they created, without seeding again.")
        parser.add_argument("--allow-production", action="store_true",
                            help="Run even when DEBUG is off. You almost certainly don't want this.")

    def handle(self, *args, reset=False, clear=False, allow_production=False, **options):
        if not settings.DEBUG and not allow_production:
            raise CommandError("DEBUG is off. Refusing to add fake data (pass --allow-production to override).")

        if clear:
            with transaction.atomic():
                count = self.delete_fake_data()
            self.stdout.write(self.style.SUCCESS(f"Deleted {count} fake accounts and their data."))
            return

        call_command("loaddata", "interest_tags", verbosity=0)

        with transaction.atomic():
            if reset:
                self.stdout.write(f"Deleted {self.delete_fake_data()} fake accounts.")
            elif User.objects.filter(username__in=[s[0] for s in STUDENTS if s[0] != "teststudent"]).exists():
                raise CommandError("Demo data already exists. Run with --reset to recreate it.")
            self.seed()

        self.stdout.write(self.style.SUCCESS(
            f"Seeded {len(STUDENTS)} students, {len(CLUBS)} clubs, {len(EVENTS)} events and "
            f"{len(LISTINGS)} listings. Sign in as any of them from the landing page (Developer login)."))

    def delete_fake_data(self):
        fakes = fake_users()
        Club.objects.filter(creator__in=fakes).delete()
        Event.objects.filter(host__in=fakes).delete()
        Conversation.objects.filter(participants__in=fakes).delete()
        count = fakes.count()
        fakes.delete()
        return count

    def seed(self):
        rng = random.Random(3356)
        now = timezone.now()
        tags = {t.name: t for t in InterestTag.objects.all()}

        def tag_list(names):
            missing = [n for n in names if n not in tags]
            if missing:
                self.stderr.write(f"  skipping unknown interest tags: {', '.join(missing)}")
            return [tags[n] for n in names if n in tags]

        users = {}
        for username, first, last, year, major_1, major_2, interests, bio in STUDENTS:
            user, created = User.objects.get_or_create(username=username, defaults={
                "first_name": first, "last_name": last, "email": f"{username}@{FAKE_EMAIL_DOMAIN}"})
            if created:
                user.set_unusable_password()
                user.save()
            profile = user.profile
            profile.class_year, profile.major_1, profile.major_2, profile.bio = year, major_1, major_2, bio
            profile.save()
            profile.interests.set(tag_list(interests))
            users[username] = user

        for a, b in FRIENDS:
            Connection.objects.get_or_create(requester=users[a], receiver=users[b], defaults={"status": "ACCEPTED"})
        for a, b in PENDING:
            Connection.objects.get_or_create(requester=users[a], receiver=users[b],
                                             defaults={"request_note": "Hey! We had a class together."})

        def backdate(messages_in_order, field, start):
            """auto_now_add ignores given times, so space out timestamps after creating."""
            for i, message in enumerate(messages_in_order):
                type(message).objects.filter(pk=message.pk).update(
                    **{field: start + timedelta(minutes=7 * i + rng.randint(0, 5))})

        for (a, b), lines in CHATS.items():
            conversation = Conversation.get_or_create_for_users(users[a], users[b])
            sent = [Message.objects.create(conversation=conversation, sender=users[s], content=text, is_read=True)
                    for s, text in lines]
            backdate(sent, "timestamp", now - timedelta(hours=rng.randint(2, 30)))
            conversation.save()

        clubs = {}
        for name, category, policy, creator, club_tags, description, mods, members in CLUBS:
            club = Club.objects.create(name=name, category=category, join_policy=policy,
                                       description=description, creator=users[creator],
                                       osi_verified=rng.random() < 0.5)
            club.tags.set(tag_list(club_tags))
            ClubMembership.objects.create(club=club, user=users[creator], role="admin", title="President")
            for mod in mods:
                ClubMembership.objects.create(club=club, user=users[mod], role="mod", title="Vice President")
            for member in members:
                ClubMembership.objects.create(club=club, user=users[member])
            clubs[name] = club
        # Approval-required clubs with someone waiting, so the review queue isn't empty
        ClubJoinRequest.objects.create(club=clubs["Heights Model UN"], applicant=users["teststudent"])
        ClubJoinRequest.objects.create(club=clubs["The Acoustics"], applicant=users["demo_emma"])

        for club_name, (title, body) in ANNOUNCEMENTS.items():
            club = clubs[club_name]
            ClubAnnouncement.objects.create(club=club, author=club.creator, title=title, body=body)
        for club_name, lines in CLUB_CHAT.items():
            sent = [ClubMessage.objects.create(club=clubs[club_name], sender=users[s], content=text)
                    for s, text in lines]
            backdate(sent, "created_at", now - timedelta(hours=rng.randint(3, 20)))

        everyone = list(users.values())
        for (title, category, host, club_name, days, hour, location, capacity, visibility,
             event_tags, slots) in EVENTS:
            start = (now + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)
            event = Event.objects.create(
                title=title, category=category, host=users[host], club=clubs.get(club_name),
                start_time=start, location=location, capacity=capacity, visibility=visibility,
                allowed_class_years=CLASS_YEAR_EVENTS.get(title, ""),
                description=f"{title}. Everyone welcome. Check the Altair page for updates.")
            event.tags.set(tag_list(event_tags))
            for item in slots:
                SignupSlot.objects.create(event=event, item=item)
            for user in rng.sample(everyone, rng.randint(3, 9)):
                if user != event.host and event.can_view(user):
                    if event.has_started:
                        # Students can't RSVP once an event starts, but "happening now" demo events still need a crowd
                        RSVP.objects.get_or_create(event=event, user=user, defaults={
                            "status": RSVP.WAITLIST if event.is_full else RSVP.GOING})
                    else:
                        event.add_rsvp(user)
            first_slot = event.slots.first()
            going = event.going().first()
            if first_slot and going:
                first_slot.claimed_by = going.user
                first_slot.save()

        listings = {}
        for i, (seller, title, price, category, condition, listing_tags, description) in enumerate(LISTINGS):
            listing = Listing.objects.create(seller=users[seller], title=title, price=price, category=category,
                                             condition=condition, tags=listing_tags, description=description)
            Listing.objects.filter(pk=listing.pk).update(created_at=now - timedelta(hours=5 * i + 1))
            listings[title] = listing

        for buyer, title, lines in INQUIRIES:
            listing = listings[title]
            conversation = Conversation.get_or_create_for_users(users[buyer], listing.seller,
                                                                require_connection=False)
            Inquiry.objects.create(listing=listing, buyer=users[buyer], conversation=conversation)
            sent = [Message.objects.create(conversation=conversation, sender=users[buyer], listing=listing,
                                           listing_event=ListingEvent.INQUIRY, content=f"Asking about {title}")]
            sent += [Message.objects.create(conversation=conversation, sender=users[s], content=text)
                     for s, text in lines]
            backdate(sent, "timestamp", now - timedelta(hours=rng.randint(1, 6)))
            conversation.save()
