# Undergraduate majors from BC's catalog: https://www.bc.edu/content/bc-web/academics/undergraduate-programs.html
# A major offered by more than one school is listed once, under the first school.

UNDECLARED = "Undeclared"

MAJORS_BY_SCHOOL = {
    "Morrissey College of Arts and Sciences": [
        "African and African Diaspora Studies",
        "Applied Physics",
        "Art History",
        "Biochemistry",
        "Biology",
        "Chemistry",
        "Classics",
        "Communication",
        "Computer Science",
        "Economics",
        "English",
        "Environmental Geoscience",
        "Environmental Studies",
        "Film Studies",
        "French",
        "Geological Sciences",
        "German Studies",
        "Hispanic Studies",
        "History",
        "Human-Centered Engineering",
        "Independent",
        "International Studies",
        "Islamic Civilization and Societies",
        "Italian",
        "Linguistics",
        "Mathematics",
        "Music",
        "Neuroscience",
        "Philosophy",
        "Physics",
        "Political Science",
        "Psychology",
        "Russian",
        "Slavic Studies",
        "Sociology",
        "Studio Art",
        "Theatre",
        "Theology",
    ],
    "Lynch School of Education and Human Development": [
        "American Heritage",
        "Applied Psychology and Human Development",
        "Elementary Education",
        "Mathematics/Computer Science",
        "Perspectives on Spanish America",
        "Secondary Education",
        "Transformative Educational Studies",
    ],
    "Carroll School of Management": [
        "Accounting",
        "Accounting for Finance and Consulting",
        "Business Analytics",
        "Finance",
        "General Management",
        "Management and Leadership",
        "Marketing",
        "Operations Management",
    ],
    "Connell School of Nursing": [
        "Global Public Health and the Common Good",
        "Nursing",
    ],
    "Woods College of Advancing Studies": [
        "Applied Data Science",
        "Applied Liberal Arts",
        "Business",
        "Criminal and Social Justice",
        "Cybersecurity",
        "Digital Communications",
        "Information Technology",
    ],
    "Messina College": [
        "General Business",
        "Health Sciences",
    ],
}

# Each major name mapped to its school
MAJORS = {major: school for school, majors in MAJORS_BY_SCHOOL.items() for major in majors}

_BY_LOWERCASE = {name.casefold(): name for name in [*MAJORS, UNDECLARED]}


def official_major(text):
    """The official spelling of a typed major, ignoring case and extra spaces, or None if it isn't on the list."""
    return _BY_LOWERCASE.get(" ".join(text.split()).casefold())
