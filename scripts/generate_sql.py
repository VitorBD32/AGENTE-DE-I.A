import os
import sys
from sqlalchemy import create_mock_engine
from app.db.models import Base

def dump(sql, *multiparams, **params):
    print(sql.compile(dialect=engine.dialect))

engine = create_mock_engine('postgresql://', dump)

with open('schema.sql', 'w') as f:
    def dump_to_file(sql, *multiparams, **params):
        f.write(str(sql.compile(dialect=engine.dialect)).strip() + ';\n')
        
    engine = create_mock_engine('postgresql://', dump_to_file)
    Base.metadata.create_all(engine, checkfirst=False)

print("Schema gerado em schema.sql")
