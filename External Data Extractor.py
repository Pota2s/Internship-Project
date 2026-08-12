from typing import TypedDict, cast
from csv import DictReader
import sqlite3 as sql3
from re import compile, Pattern, match, Match
from json import loads, dumps
from rapidfuzz import process,fuzz

NULLS : set[str] = {"null","undefined",'','n.'}
DELIMITER : str = ","

country_list : dict[str, str] = dict()
rejected_data : list[str] = list()

with open("countries.json","r") as f:
    country_data = loads(f.read())
    for country in country_data:
        country_list[country["name"]] = country["alpha2"]
# Tier 0: Definite University
UNI_KEYWORDS = ["University", "Universiti", "Universidad", "Université", "Universität", "Polytechnic"]
# Tier 1: Definite Institutions
INST_KEYWORDS = ["College", "Institute", "Academy"]
# Tier 2: The Ambiguous Middle
SCHOOL_KEYWORDS = ["School", "Ecole", "Escuela", "Scuola"]
# Tier 3: Sub-units / Departments
DEPT_KEYWORDS = ["Department", "Dept", "Faculty", "Division", "Laboratory", "Lab", "Unit", "Section", "Group", "Center", "Centre","Program"]

HOME_KEYWORDS = ["BINUS","Bina Nusantara","Binus"]

def affiliation_parser(entry: str, name_fields: int = 1) -> dict[str, str | None]:
    # Handle empty/null inputs early
    if not entry or entry.strip().lower() in ["null", "undefined"]:
        return {"institution": None, "dept": None, "country": None}

    fields = [a.strip() for a in entry.split(",")]
    fields = fields[name_fields:]

    results: dict[str, str | None] = {"institution": None, "dept": None, "country": None}
    scores = {"uni": 0.0,"inst": 0.0, "dept": 0.0, "school": 0.0}
    candidates: dict[str, str | None] = {"inst": None, "dept": None, "school": None} 
    
    for field in fields:
        # 1. Country Check (Priority)
        if field in country_list:
            results["country"] = country_list[field]
            continue
            
        # 2. Scoring with None-safety
        u_match = process.extractOne(field, UNI_KEYWORDS, scorer=fuzz.partial_token_ratio)
        if u_match and u_match[1] > scores['uni']:
            scores['uni'], candidates['uni'] = u_match[1], field

        i_match = process.extractOne(field, INST_KEYWORDS, scorer=fuzz.partial_ratio)
        if i_match and i_match[1] > scores['inst']:
            scores['inst'], candidates['inst'] = i_match[1], field

        s_match = process.extractOne(field, SCHOOL_KEYWORDS, scorer=fuzz.partial_ratio)
        if s_match and s_match[1] > scores['school']:
            scores['school'], candidates['school'] = s_match[1], field

        d_match = process.extractOne(field, DEPT_KEYWORDS, scorer=fuzz.partial_ratio)
        if d_match and d_match[1] > scores['dept']:
            scores['dept'], candidates['dept'] = d_match[1], field

    # --- TIER RESOLUTION ---
    
    # Tier 0: Definite University
    if scores["uni"] >= 80.0:
        results["institution"] = candidates["uni"]

    # Tier 1: Main Institution
    if scores["inst"] >= 80.0:
        if results["institution"] is None:
            results["institution"] = candidates["inst"]
        elif results["dept"] is None and candidates["inst"] != results["institution"]:
            results["dept"] = candidates["inst"]        

    # Tier 2: School (Can be Inst or Dept)
    if scores["school"] >= 80.0:
        if results["institution"] is None:
            results["institution"] = candidates["school"]
        elif results["dept"] is None and candidates["school"] != results["institution"]:
            results["dept"] = candidates["school"]

    # Tier 3: Department (Only fills empty slots)
    if scores["dept"] >= 80.0:
        if results["institution"] is None:
            results["institution"] = candidates["dept"]
        elif results["dept"] is None and candidates["dept"] != results["institution"]:
            results["dept"] = candidates["dept"]
    
    # if results["dept"] is None:
    #     print("\033[32m",candidates,scores,"\033[0m")
    
    return results

def binus_detector(institution : str) -> bool:
    match = process.extractOne(institution,HOME_KEYWORDS,scorer=fuzz.partial_ratio)
    
    if match is not None and  match[1] > 95.0:
        return True
    return False 

    
connection : sql3.Connection = sql3.connect("./scopus_analysis.db")

cursor : sql3.Cursor = connection.cursor()

FULL_NAME_PATTERN : Pattern = compile(r"(.+) \((\d+)\)")

def create_or_get_institution(institution : str, country : str | None = None, is_binus : bool = False):
    cursor.execute("SELECT id FROM affiliations WHERE name = ?", (institution,))
    result = cursor.fetchone()

    if result is not None:
        return result[0]
    
    cursor.execute("INSERT OR REPLACE INTO affiliations (name,country,is_binus) VALUES (?, ?, ?)", (institution,country,is_binus))
    return cursor.lastrowid
    


FIELD_MAP = {"Author full names" : "author_full_name",
              "Title" : "title", 
              "Year" : "year",
              "Cited by" : "cite_count",
              "DOI" : "doi",
              "Authors with affiliations" : "author_affiliation",
              "Abstract" : "abstract",
              "Author Keywords" : "author_keywords",
              "ISSN" : "issn",
              "ISBN" : "isbn",
              "Source title" : "source_title",
              "EID" : "eid"}

class ScopusRow(TypedDict):
    author_full_name : str
    title : str
    year : str
    cite_count : str
    doi : str
    author_affiliation : str
    abstract : str
    author_keywords : str
    issn : str
    isbn : str
    source_title : str
    eid : str 


cursor.execute("DROP TABLE IF EXISTS entries")
cursor.execute("""
                CREATE TABLE IF NOT EXISTS entries (
                    eid TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    year INTEGER,
                    source_title TEXT NOT NULL,
                    source_issn TEXT,
                    cited_by INTEGER,
                    abstract TEXT,
                    FOREIGN KEY(source_issn) REFERENCES sources(issn)
                )
                """)

cursor.execute("DROP TABLE IF EXISTS authors_names")
cursor.execute("""
               CREATE TABLE IF NOT EXISTS authors_names(
                    author_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    PRIMARY KEY(author_id, name),
                    FOREIGN KEY(author_id) REFERENCES authors_entries(author_id)
               )""")

cursor.execute("DROP TABLE IF EXISTS affiliations")
cursor.execute("""
               CREATE TABLE IF NOT EXISTS affiliations( 
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               name TEXT UNIQUE NOT NULL,
               country TEXT,
               is_binus BOOLEAN DEFAULT 0 CHECK(is_binus IN (0, 1))
               )
               """)

cursor.execute("DROP TABLE IF EXISTS departments")
cursor.execute("""
               CREATE TABLE IF NOT EXISTS departments(
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               affiliation_id INTEGER,
               FOREIGN KEY (affiliation_id) REFERENCES affiliations(id)
               )
               """)

cursor.execute("CREATE INDEX affiliations_name ON affiliations(name)")

cursor.execute("DROP TABLE IF EXISTS authors_entries")
cursor.execute("""
                CREATE TABLE IF NOT EXISTS authors_entries (
                entry_id TEXT NOT NULL,
                author_id TEXT NOT NULL,
                author_order INTEGER NOT NULL,
                department_id INTEGER,
                affiliation_id INTEGER,
                PRIMARY KEY(entry_id, author_id),
                FOREIGN KEY(entry_id) REFERENCES entries(eid),
                FOREIGN KEY(department_id) REFERENCES departments(id),
                FOREIGN KEY(affiliation_id) REFERENCES affiliations(id)
                )
               """)

cursor.execute("DROP TABLE IF EXISTS scimago_sources")
cursor.execute("""
               CREATE TABLE scimago_sources (
               issn TEXT PRIMARY KEY,
               rank INTEGER,
               title TEXT,
               sjr_best_quartile TEXT
               )
               """)

cursor.execute("""DROP VIEW IF EXISTS authors""")
cursor.execute("""
               CREATE VIEW IF NOT EXISTS authors AS
               SELECT author_id, MIN(name) AS name FROM authors_names 
               GROUP BY author_id 
               """)

ID_PATTERN : Pattern = compile(r" ?(.*)\, (.*) \((\d*)\)")

class ScimagoRow(TypedDict):
    rank : str
    title : str
    issn : str
    sjr_best_quartile : str

caught_nulls : set[str] = set()
lengths = dict()

def normalize_name(name : str) -> str:
    segments = name.split(", ")
    if len(segments) > 1:
        return " ".join(reversed(segments))
    return name

def to_initials(name : str):
    segments = normalize_name(name).split()
    out = ""
    for idx, segment in enumerate(segments, 1):
        if idx < len(segments):
            out += f"{segment[0].upper()}."
            continue
        return (out + f" {segment.capitalize()}").lstrip()


with open("./export_BINUS Scopus 2026.csv","r",encoding="utf-8-sig") as f:
    reader = DictReader(f,delimiter=DELIMITER)
    
    affiliation_results : dict[str, int] = {"success" : 0, "partial" : 0, "failure" : 0}
    for row in reader:
        # print(row)
        for key, value in row.items():
            # print(value)
            row[key] = value.strip()
            if value == "":
                row[key] = None
        filtered = {FIELD_MAP[k]: row[k] for k in FIELD_MAP if k in row}
        scopus_row : ScopusRow = cast(ScopusRow,filtered)
        possible_affiliations : set = set() 

        cursor.execute(
            "INSERT OR IGNORE INTO entries (eid,title,year,source_title,source_issn,cited_by,abstract) VALUES (?,?,?,?,?,?,?)",
            (scopus_row["eid"],scopus_row["title"], scopus_row["year"], scopus_row["source_title"], scopus_row["issn"], scopus_row["cite_count"], scopus_row["abstract"]))
        
        entry_id = scopus_row["eid"]

        author_full_names = scopus_row["author_full_name"].split("; ") #type: ignore
        author_affiliations = scopus_row["author_affiliation"].split("; ")
        authors = zip(author_full_names,author_affiliations)
        for idx, author in enumerate(authors,1):
            author_split : Match | None = match(FULL_NAME_PATTERN,author[0])
            if author_split is not None: #type: ignore
                author_name = normalize_name(author_split.group(1))
                results = affiliation_parser(author[1])

                if(all(results.values())):
                    affiliation_results["success"] += 1
                elif(any(results.values())):
                    affiliation_results["partial"] += 1
                else:
                    affiliation_results["failure"] += 1
                institution = results.get("institution",None)
                department = results.get("department",None)
                country = results.get("country",None)

                is_binus = False
                
                if type(institution) is str:
                    is_binus = binus_detector(institution)
                    # if is_binus : print("\033[32m",results,author[1],"\033[0m",sep=" ")
                    # else : print("\033[31m",results,author[1],"\033[0m",sep=" ")
                
                institution_id = None

                if institution is not None:
                    institution_id = create_or_get_institution(institution, country, is_binus)

                cursor.execute("INSERT OR IGNORE INTO authors_entries (entry_id, author_id, department_id, affiliation_id ,author_order) VALUES (?, ?, ?, ?, ?)",
                                (entry_id,author_split.group(2),None,institution_id,idx))
                
                cursor.execute("INSERT OR IGNORE INTO authors_names(author_id, name) VALUES (?,?)",(author_split.group(2),author_name))
                # cursor.execute("SELECT * FROM authors_names WHERE name = ?", (author_name,))
                # results = cursor.fetchall()
                # if len(results) > 1 : print(results)
                # cursor.execute("SELECT * FROM authors_names WHERE author_id = ?", (author_split.group(2),))
                # results = cursor.fetchall()

                


        

        # cursor.execute("SELECT e.eid, e.source_issn, a.name FROM authors_entries AS ae JOIN authors AS a ON ae.author_id = a.author_id join entries e ON e.eid = ae.entry_id WHERE entry_id = ?", (entry_id,))
        # print(*cursor.fetchall(),sep="\n")
    print(affiliation_results)

        
with open("./Data Scimagojr 2024.csv","r",encoding="utf-8-sig",newline="") as scimago:
        csv_reader = DictReader(scimago)
        for line in csv_reader:
            issn = line["issn"]
            rank = line["rank"]
            title = line["title"]
            quartile = line["sjr_best_quartile"]
            for segment in issn.split(","):
                cursor.execute("INSERT OR IGNORE INTO scimago_sources (issn,rank,title,sjr_best_quartile) VALUES (?,?,?,?)",
                               (segment.strip(),rank,title,quartile))
                print((segment.strip(),rank,title,quartile))

cursor.execute("""DROP VIEW IF EXISTS author_to_papers""")
cursor.execute("""
               CREATE VIEW IF NOT EXISTS author_to_papers AS
               SELECT *
               FROM authors AS a
               JOIN authors_entries AS ae ON ae.author_id = a.author_id
               JOIN entries AS e ON ae.author_id = e.eid
               """)

with open("rejected_entries.json", "w") as f:
    f.write(dumps(rejected_data,indent=2))

connection.commit()