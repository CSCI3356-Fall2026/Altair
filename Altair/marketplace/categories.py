"""Marketplace listing categories and the student interests each one relates to.

CATEGORY_GROUPS feeds the grouped dropdown on the post form and the browse filter. CATEGORY_INTERESTS links
categories to InterestTag names (users/fixtures/interest_tags.json) for "Items you might like" on the home page.
To add a category, add it to a group below and, if it fits any interests, to CATEGORY_INTERESTS.
"""

CATEGORY_GROUPS = [
    ("Academic", [
        ("textbooks", "Textbooks"),
        ("course_materials", "Course Materials & Lab Gear"),
        ("school_supplies", "School & Office Supplies"),
        ("calculators", "Calculators"),
        ("books", "Books & Novels"),
    ]),
    ("Electronics", [
        ("laptops", "Laptops & Computers"),
        ("computer_accessories", "Computer Accessories"),
        ("phones_tablets", "Phones & Tablets"),
        ("audio", "Headphones & Speakers"),
        ("tv_monitors", "TVs & Monitors"),
        ("cameras", "Cameras & Photo Gear"),
        ("gaming", "Video Games & Consoles"),
        ("smart_home", "Smart Home & Gadgets"),
    ]),
    ("Dorm & Home", [
        ("furniture", "Furniture"),
        ("bedding", "Bedding & Linens"),
        ("dorm_decor", "Decor & Posters"),
        ("lighting", "Lamps & Lighting"),
        ("storage", "Storage & Organization"),
        ("appliances", "Mini Fridges & Appliances"),
        ("kitchen", "Kitchen & Dining"),
        ("cleaning", "Cleaning & Laundry"),
        ("bath", "Bath & Shower"),
        ("plants", "Plants & Garden"),
        ("tools", "Tools & Home Improvement"),
    ]),
    ("Clothing & Accessories", [
        ("clothing", "Clothing"),
        ("outerwear", "Coats & Outerwear"),
        ("shoes", "Shoes"),
        ("formalwear", "Formal & Business Attire"),
        ("costumes", "Costumes & Themed Outfits"),
        ("bc_gear", "BC Apparel & Gear"),
        ("bags", "Bags & Backpacks"),
        ("jewelry", "Jewelry & Watches"),
        ("health_beauty", "Health & Beauty"),
    ]),
    ("Sports & Outdoors", [
        ("sports", "Sports Equipment"),
        ("fitness", "Fitness & Gym"),
        ("athletic_wear", "Athletic Wear"),
        ("outdoor", "Camping & Hiking"),
        ("winter_sports", "Ski & Snowboard"),
        ("bikes", "Bikes & Scooters"),
    ]),
    ("Hobbies & Entertainment", [
        ("instruments", "Musical Instruments"),
        ("music_movies", "Vinyl, CDs & Movies"),
        ("art_supplies", "Art & Craft Supplies"),
        ("board_games", "Board Games & Puzzles"),
        ("tickets", "Tickets"),
        ("party", "Party & Tailgate Supplies"),
        ("collectibles", "Collectibles & Memorabilia"),
    ]),
    ("Everything Else", [
        ("travel", "Luggage & Travel"),
        ("car", "Car Accessories"),
        ("pets", "Pet Supplies"),
        ("other", "Other"),
    ]),
]

CATEGORY_CHOICES = CATEGORY_GROUPS
CATEGORY_LABELS = {value: label for _, options in CATEGORY_GROUPS for value, label in options}

ACADEMIC_SUBJECTS = [
    "Accounting", "Biology", "Chemistry", "Computer Science", "Data Science", "Economics", "Education",
    "Environmental Studies", "Finance", "Foreign Languages", "History", "Literature", "Mathematics",
    "Neuroscience", "Philosophy", "Physics", "Political Science", "Pre-Law", "Pre-Med", "Psychology",
    "Public Policy", "Sociology", "Theology", "Research", "Study Groups",
]

CATEGORY_INTERESTS = {
    "textbooks": ACADEMIC_SUBJECTS,
    "course_materials": ["Biology", "Chemistry", "Neuroscience", "Physics", "Pre-Med", "Research",
                         "Environmental Studies"],
    "school_supplies": ["Study Groups", "Research", "Education"],
    "calculators": ["Mathematics", "Physics", "Chemistry", "Accounting", "Finance", "Economics",
                    "Data Science", "Investment Banking"],
    "books": ["Reading", "Literature", "Creative Writing", "Philosophy", "History", "Theology", "Podcasts"],
    "laptops": ["Computer Science", "Software Engineering", "Data Science", "Artificial Intelligence",
                "Cybersecurity", "UX Design", "Gaming", "Film"],
    "computer_accessories": ["Computer Science", "Software Engineering", "Data Science", "Cybersecurity",
                             "Gaming", "UX Design"],
    "phones_tablets": ["Drawing", "UX Design", "Photography", "Software Engineering"],
    "audio": ["Music", "Podcasts", "Live Music", "Concerts", "Running"],
    "tv_monitors": ["Gaming", "Movie Nights", "Film", "Software Engineering"],
    "cameras": ["Photography", "Film", "Journalism", "Travel"],
    "gaming": ["Gaming", "Game Nights"],
    "smart_home": ["Computer Science", "Software Engineering", "Artificial Intelligence"],
    "furniture": ["Thrifting"],
    "dorm_decor": ["Thrifting", "Painting", "Drawing", "Film", "Music"],
    "kitchen": ["Cooking", "Baking", "Brunch", "Food Adventures"],
    "appliances": ["Cooking", "Baking", "Brunch"],
    "plants": ["Gardening", "Environmental Studies"],
    "clothing": ["Fashion", "Thrifting"],
    "outerwear": ["Fashion", "Thrifting", "Hiking", "Skiing", "Snowboarding"],
    "shoes": ["Fashion", "Thrifting", "Running"],
    "formalwear": ["Fashion", "Career Networking", "Internships", "Consulting", "Investment Banking",
                   "Social Dancing", "Dance", "Debate", "Student Government"],
    "costumes": ["Parties", "Dance", "Comedy", "Fashion"],
    "bc_gear": ["Football", "Hockey", "Basketball", "Tailgates"],
    "bags": ["Fashion", "Travel", "Hiking"],
    "jewelry": ["Fashion", "Thrifting"],
    "health_beauty": ["Fashion"],
    "sports": ["Baseball", "Basketball", "Football", "Golf", "Hockey", "Lacrosse", "Rugby", "Soccer", "Softball",
               "Swimming", "Table Tennis", "Tennis", "Ultimate Frisbee", "Volleyball"],
    "fitness": ["Running", "Swimming", "Cycling", "Rock Climbing", "Rugby", "Football"],
    "athletic_wear": ["Running", "Soccer", "Basketball", "Volleyball", "Tennis", "Dance", "Lacrosse"],
    "outdoor": ["Hiking", "Rock Climbing", "Travel", "Environmental Studies"],
    "winter_sports": ["Skiing", "Snowboarding"],
    "bikes": ["Cycling"],
    "instruments": ["Music", "Guitar", "Piano", "Singing", "Open Mic Nights"],
    "music_movies": ["Music", "Live Music", "Film", "Movie Nights"],
    "art_supplies": ["Drawing", "Painting", "Photography", "Creative Writing"],
    "board_games": ["Board Games", "Chess", "Game Nights", "Trivia Nights"],
    "tickets": ["Concerts", "Live Music", "Comedy", "Football", "Hockey", "Basketball", "Tailgates"],
    "party": ["Parties", "Tailgates", "Birthday Celebrations", "Karaoke"],
    "collectibles": ["Thrifting", "History"],
    "travel": ["Travel"],
}


def categories_for_interests(interest_names):
    """Category values related to any of the given interest names (case-insensitive)."""
    wanted = {name.casefold() for name in interest_names}
    return {category for category, interests in CATEGORY_INTERESTS.items()
            if wanted & {name.casefold() for name in interests}}
