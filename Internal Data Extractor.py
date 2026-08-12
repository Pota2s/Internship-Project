import sqlite3 as sql3
from csv import DictReader
from pathlib import Path
from typing import cast,Optional, TypedDict
from rapidfuzz import process, fuzz, utils
from json import dumps,load
from collections import defaultdict
from typing import Any

connection : sql3.Connection = sql3.connect(r"./scopus_analysis.db")
cursor : sql3.Cursor = connection.cursor() 

cursor.execute("DROP TABLE IF EXISTS binus_lecturer")
cursor.execute("""
               CREATE TABLE IF NOT EXISTS binus_lecturer(
                id INTEGER PRIMARY KEY AUTOINCREMENT,    
                name TEXT NOT NULL,
                lecturer_code TEXT UNIQUE,
                faculty TEXT,
                field TEXT
               )
               """)
cursor.execute("DROP TABLE IF EXISTS lecturers_authors")
cursor.execute("""
               CREATE TABLE IF NOT EXISTS lecturers_authors(
                lecturer_code TEXT NOT NULL,
                author_id TEXT NOT NULL,
                PRIMARY KEY(lecturer_code,author_id)
                )
               """)

class TypedRow(TypedDict):
    lecturer_code : str
    scopus_id : str
    real_name : str
    faculty_field : str

class Lecturer:
    name : str
    lecturer_code : str
    faculty : str
    field : str

    def __init__(self,
                 name: str,
                 lecturer_code : str,
                 faculty : str,
                 field : str) -> None:
        self.name = name
        self.lecturer_code = lecturer_code
        self.faculty = faculty
        self.field = field
    
    def __repr__(self) -> str:
        return f"{self.name} | {self.lecturer_code} | {self.faculty} - {self.field}"
class Matcher:

    connection : sql3.Connection
    cursor : sql3.Cursor
    key : dict[str,list[str]]

    def __init__(self,database : str):
        self.connection = sql3.connect(database)
        self.cursor = self.connection.cursor()

        self.cursor.execute("""
                            SELECT DISTINCT an.name, an.author_id
                            FROM authors_names an
                            JOIN authors_entries ae
                            ON ae.author_id = an.author_id
                            JOIN affiliations a
                            ON ae.affiliation_id = a.id
                            WHERE a.is_binus = 1
                            """)
        
        self.key = defaultdict(list)
        for name, scopus_id in self.cursor:
            self.key[name].append(scopus_id)
        self.key = dict(self.key)
        # print(digested_data)
        # pprint(self.key)
            
    def _to_initial(self,name : str) -> str:
        segments = name.split()
        ret_val = ""
        for idx, segment in enumerate(segments, start= 1):
            if idx == len(segments):
                ret_val += f"{segment}"
                break
            ret_val += f"{segment[0].upper()}. "
        
        return ret_val

    def _to_initials_middle(self,name : str) -> str:
        segments = name.split()
        ret_val = ""
        for idx, segment in enumerate(segments, start= 1):
            if idx == len(segments):
                ret_val += f"{segment}"
                break
            if idx == 1:
                ret_val += f"{segment} "
                continue
            ret_val += f"{segment[0].upper()}. "
        
        return ret_val

    def match(self, name : str) -> list[tuple[str,str,float,str]]:
        results : list[tuple[str,str,float,str]]= []

        hits = []

        if self.key.get(name, None) is not None:
            results.extend([(name, a,100.0,"exact") for a in self.key[name]])
            hits.append(name)

        temp_name = name + " " + name
        if self.key.get(temp_name, None) is not None:
            results.extend((temp_name, a,100.0,"exact") for a in self.key[temp_name])
            hits.append(temp_name)

        initials = self._to_initial(name)
        if self.key.get(initials,None) is not None:
            results.extend([(initials, a,100.0,"initials") for a in self.key[initials]])
            hits.append(initials)

        if len(name.split()) > 2:
            initials = self._to_initials_middle(name)
        if self.key.get(initials,None) is not None:
            results.extend([(initials, a,100.0,"initials") for a in self.key[initials]])
            hits.append(initials)

        processed_name = ""

        for segment in name.split(" "):
            if segment.endswith("."):
                continue
            processed_name += f"{segment} "
        

        top_5 = process.extract(processed_name,self.key.keys(),scorer=fuzz.WRatio,processor=utils.default_process,limit=5)

        for a in top_5:
            if a[0] in hits:
                continue
            results.extend([(a[0],sid,a[1],"uncertain" if a[1] < 95 else "fuzzy") for sid in self.key[a[0]]])

        print(name,len(results))
        return results
        
matcher = Matcher(r"./scopus_analysis.db")
diagnostics : dict = {"uncertain":defaultdict(list),
                      "exact":defaultdict(list),
                      "fuzzy":defaultdict(list),
                      "initials":defaultdict(list)}
reader : DictReader

with open(r"IP Analytic HKI.xlsx - Data_Dosen.csv","r") as f:
    reader = DictReader(f)

    for data in reader:
        
        name = data["Nama Dosen"].split(",")[0] 
        split_name = name.split(" ")

        last_index = 0
        for index, segment in enumerate(split_name):
            if "." not in segment:
                last_index = index
                break

        name = " ".join(split_name[last_index:])

        lecturer : Lecturer = Lecturer(name=name,
                                        lecturer_code=data["Kode Dosen"],
                                        faculty=data["Fakultas Internal"],
                                        field=data["Nama Program"])
        
        cursor.execute("INSERT OR IGNORE INTO binus_lecturer (name, faculty, field, lecturer_code) VALUES (?, ?, ?, ?)",
                        (lecturer.name, lecturer.faculty,lecturer.field,lecturer.lecturer_code))
        
        results = matcher.match(lecturer.name)

        matched_ids = [(result[1],result[3]) for result in results]

        for scopus_id,status in matched_ids:
            if status in ("uncertain",):
                continue
            if status in ("fuzzy",) and not lecturer.name.rstrip().endswith("."):
                continue
            cursor.execute("INSERT OR IGNORE INTO lecturers_authors(lecturer_code,author_id) VALUES (?, ?)"
                            ,(lecturer.lecturer_code,scopus_id))

        for result in results:
            diagnostics[result[-1]][lecturer.name].append(result[:-1])

with open("lecturers_diagnostics.json","w") as f:
    f.write(dumps(diagnostics,indent=2))


EXCEPTION_DIRECTORY : Path = Path("lecturers_exceptions.json")

if EXCEPTION_DIRECTORY.exists():
    exception_dict : list[dict[str,Any]]
    with open(EXCEPTION_DIRECTORY,"r") as f:
        exception_dict = load(f)

connection.commit()



# cursor.execute("DROP VIEW IF EXISTS binus_authors_faculty")
# cursor.execute("""
#                CREATE VIEW IF NOT EXISTS binus_authors_faculty AS
#                SELECT bl.faculty, COUNT(*) FROM binus_lecturer AS bl
#                JOIN authors AS a ON bl.scopus_id = a.scopus_id
#                WHERE lecturer_code IS NOT NULL AND bl.scopus_id IS NOT NULL
#                GROUP BY bl.faculty
#                """)

# cursor.execute("SELECT * FROM binus_authors ORDER BY lecturer_code WHERE id IS LIMIT 300")

# print(*cursor.fetchall(),sep="\n")        
    