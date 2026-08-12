from csv import DictReader, writer
from pathlib import Path
from dataclasses import dataclass
from typing import Iterable
import sqlite3 as sql3

scimago_files : Path = Path("./Scimago")

@dataclass
class Year_Entry:
    h_index : int
    total_documents : int
    sjr_raw : float
    sjr_quartile : str
    categories : list[str]
    areas : list[str]

@dataclass
class Source:
    issn : str
    sourceid : str
    title : str
    yearly_stats : dict[int,Year_Entry]

stats : dict[str, Source] = dict()
for file in scimago_files.glob("*[0-9].csv"):
    year : int = int(file.name.removeprefix("scimagojr ").removesuffix(".csv"))
    with open(file,'r', encoding="utf-8-sig") as f:
        reader = DictReader(f,delimiter=";")
        for line in reader:
            source_stat = stats.get(line["Sourceid"],None)
            yearly_stats : dict[int,Year_Entry]
            if source_stat is None:
                yearly_stats = dict()
            else:
                yearly_stats = source_stat.yearly_stats
            year_entry : Year_Entry = Year_Entry(
                                                int(line["H index"]),
                                                int(line[f"Total Docs. ({year})"]),
                                                float("0" + line["SJR"].replace(",",".")),
                                                line["SJR Best Quartile"],
                                                line["Categories"].split("; "),
                                                line["Areas"].split("; "))
            yearly_stats[year] = year_entry
            for issn in line["Issn"].split(", "):
                stats[line["Sourceid"]] = Source(issn,line["Sourceid"],line["Title"],yearly_stats)

with open(scimago_files / "scimago_compiled.csv","w",newline="",encoding="utf-8-sig") as f:
    csv_writer = writer(f)
    csv_writer.writerow("Source Id, Title, Issn, 2009 Best Quartile, 2010 Best Quartile, 2011 Best Quartile, 2012 Best Quartile, 2013 Best Quartile, 2014 Best Quartile, 2015 Best Quartile, 2016 Best Quartile, 2017 Best Quartile, 2018 Best Quartile, 2019 Best Quartile, 2020 Best Quartile, 2021 Best Quartile, 2022 Best Quartile, 2023 Best Quartile, 2024 Best Quartile, 2025 Best Quartile".split(", "))
    
    def extract(stats : Iterable[Source]):
        for stat in stats:
            yearly_quartiles : list[str] = []
            for i in range(2009,2026):
                quartile : str | Year_Entry | None = stat.yearly_stats.get(i,None)
                if quartile is None:
                    quartile = "-"
                else:
                    quartile = quartile.sjr_quartile
                yearly_quartiles.append(quartile)
            yield (stat.sourceid,stat.title,stat.issn,*yearly_quartiles)

    csv_writer.writerows(extract(stats.values()))

connection : sql3.Connection = sql3.connect(r"./scopus_analysis.db")
cursor : sql3.Cursor = connection.cursor()

def extract_stats(stats : Iterable[Source]):
    for stat in stats:
        yield (stat.sourceid,stat.issn,stat.title,stat.yearly_stats)

def extract_yearly(source_id, stats : dict[int,Year_Entry]):
    for year,stat in stats.items():
        yield(source_id,year,stat.sjr_quartile)

cursor.execute("DROP TABLE scimago_titles")
cursor.execute("""
               CREATE TABLE IF NOT EXISTS scimago_titles(
                    sid TEXT,
                    issn TEXT,
                    title TEXT,
                    PRIMARY KEY (sid, issn)
               )
               """)
cursor.execute("DROP TABLE scimago_yearly")

cursor.execute("""
               CREATE TABLE IF NOT EXISTS scimago_yearly(
                    sid TEXT,
                    year INTEGER,
                    best_quartile TEXT,
                    PRIMARY KEY(sid, year),
                    FOREIGN KEY (sid) REFERENCES scimago_titles(sid)
               )
               """)

for entry in extract_stats(stats.values()):
    *identifier, yearly_stats = entry
    cursor.execute("""
                   INSERT INTO scimago_titles 
                   (sid, issn, title) 
                   VALUES 
                   (?, ?, ?)
                   """,identifier)
    
    cursor.executemany("""
                        INSERT INTO scimago_yearly 
                        (sid, year, best_quartile) 
                        VALUES 
                        (?, ?, ?)""",
                        extract_yearly(identifier[0],yearly_stats))
    

cursor.execute("DROP VIEW IF EXISTS scimago_sources_compiled")
cursor.execute("""
               CREATE VIEW IF NOT EXISTS scimago_sources_compiled AS 
               SELECT st.sid AS sid, issn AS issn, title AS title, year AS year, best_quartile AS best_quartile FROM scimago_titles st
                JOIN scimago_yearly sy
                ON st.sid = sy.sid
                """)
        
connection.commit()