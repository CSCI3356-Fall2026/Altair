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
                         "Environmental Studies", "Engineering", "Nursing", "Pre-Dental", "Astronomy", "Geology"],
    "school_supplies": ["Study Groups", "Research", "Education"],
    "calculators": ["Mathematics", "Physics", "Chemistry", "Accounting", "Finance", "Economics", "Data Science",
                    "Investment Banking", "Statistics", "Engineering", "Business Analytics"],
    "books": ["Reading", "Literature", "Creative Writing", "Philosophy", "History", "Theology", "Podcasts",
              "Book Club", "Poetry", "Comics", "Classics"],
    "laptops": ["Computer Science", "Software Engineering", "Data Science", "Artificial Intelligence",
                "Cybersecurity", "UX Design", "Gaming", "Film", "Web Development", "Mobile Development",
                "Game Development", "Graphic Design", "Animation", "Music Production", "Hackathons"],
    "computer_accessories": ["Computer Science", "Software Engineering", "Data Science", "Cybersecurity", "Gaming",
                             "UX Design", "Esports", "Game Development", "Web Development"],
    "phones_tablets": ["Drawing", "UX Design", "Photography", "Software Engineering", "Digital Art", "Animation",
                       "Mobile Development"],
    "audio": ["Music", "Podcasts", "Live Music", "Concerts", "Running", "DJing", "Music Production"],
    "tv_monitors": ["Gaming", "Movie Nights", "Film", "Software Engineering", "Esports", "Watch Parties"],
    "cameras": ["Photography", "Film", "Journalism", "Travel", "Videography"],
    "gaming": ["Gaming", "Game Nights", "Esports"],
    "smart_home": ["Computer Science", "Software Engineering", "Artificial Intelligence", "Robotics"],
    "furniture": ["Thrifting"],
    "dorm_decor": ["Thrifting", "Painting", "Drawing", "Film", "Music", "Anime", "Vintage Fashion"],
    "kitchen": ["Cooking", "Baking", "Brunch", "Food Adventures", "Vegan Cooking", "Coffee", "Tea", "Potlucks",
                "Nutrition"],
    "appliances": ["Cooking", "Baking", "Brunch", "Coffee", "Tea"],
    "plants": ["Gardening", "Environmental Studies"],
    "clothing": ["Fashion", "Thrifting", "Vintage Fashion"],
    "outerwear": ["Fashion", "Thrifting", "Hiking", "Skiing", "Snowboarding"],
    "shoes": ["Fashion", "Thrifting", "Running", "Sneakers", "Marathons"],
    "formalwear": ["Fashion", "Career Networking", "Internships", "Consulting", "Investment Banking",
                   "Social Dancing", "Dance", "Debate", "Student Government", "Formals", "Model UN", "Mock Trial",
                   "Public Speaking"],
    "costumes": ["Parties", "Dance", "Comedy", "Fashion", "Theater", "Musicals", "Anime"],
    "bc_gear": ["Football", "Hockey", "Basketball", "Tailgates", "Game Day"],
    "bags": ["Fashion", "Travel", "Hiking"],
    "jewelry": ["Fashion", "Thrifting"],
    "health_beauty": ["Fashion", "Wellness"],
    "sports": ["Baseball", "Basketball", "Football", "Golf", "Hockey", "Lacrosse", "Rugby", "Soccer", "Softball",
               "Swimming", "Table Tennis", "Tennis", "Ultimate Frisbee", "Volleyball", "Squash", "Badminton",
               "Pickleball", "Field Hockey", "Water Polo", "Fencing", "Boxing", "Martial Arts", "Club Sports",
               "Intramurals"],
    "fitness": ["Running", "Swimming", "Cycling", "Rock Climbing", "Rugby", "Football", "Weightlifting", "Yoga",
                "Pilates", "Boxing", "Martial Arts", "Wellness", "Triathlon"],
    "athletic_wear": ["Running", "Soccer", "Basketball", "Volleyball", "Tennis", "Dance", "Lacrosse", "Yoga",
                      "Pilates", "Track and Field", "Cross Country", "Marathons"],
    "outdoor": ["Hiking", "Rock Climbing", "Travel", "Environmental Studies", "Camping", "Backpacking", "Fishing",
                "Birdwatching", "Road Trips"],
    "winter_sports": ["Skiing", "Snowboarding", "Ice Skating"],
    "bikes": ["Cycling", "Triathlon", "Skateboarding"],
    "instruments": ["Music", "Guitar", "Piano", "Singing", "Open Mic Nights", "Band", "Orchestra", "Jazz", "Choir",
                    "A Cappella", "Music Production"],
    "music_movies": ["Music", "Live Music", "Film", "Movie Nights", "Vinyl Records", "Jazz", "Musicals"],
    "art_supplies": ["Drawing", "Painting", "Photography", "Creative Writing", "Sculpture", "Pottery",
                     "Calligraphy", "Knitting", "Crochet", "Sewing", "Digital Art"],
    "board_games": ["Board Games", "Chess", "Game Nights", "Trivia Nights", "Puzzles", "Crosswords",
                    "Tabletop RPGs"],
    "tickets": ["Concerts", "Live Music", "Comedy", "Football", "Hockey", "Basketball", "Tailgates"],
    "party": ["Parties", "Tailgates", "Birthday Celebrations", "Karaoke", "Formals", "Watch Parties", "Game Day"],
    "collectibles": ["Thrifting", "History", "Comics", "Anime", "Sneakers", "Vinyl Records"],
    "car": ["Cars", "Road Trips"],
    "pets": ["Pets", "Dogs", "Cats"],
    "travel": ["Travel", "Study Abroad", "Road Trips", "Backpacking"],
}


def categories_for_interests(interest_names):
    """Category values related to any of the given interest names (case-insensitive)."""
    wanted = {name.casefold() for name in interest_names}
    return {category for category, interests in CATEGORY_INTERESTS.items()
            if wanted & {name.casefold() for name in interests}}
