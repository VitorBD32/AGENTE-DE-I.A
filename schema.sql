CREATE TABLE jobs (
	id VARCHAR NOT NULL, 
	status VARCHAR, 
	prompt VARCHAR, 
	path VARCHAR NOT NULL, 
	structured INTEGER, 
	fast INTEGER, 
	no_llm INTEGER, 
	result_url VARCHAR, 
	error VARCHAR, 
	processing_metadata JSON, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);
CREATE TABLE documents (
	id VARCHAR NOT NULL, 
	job_id VARCHAR, 
	document_id VARCHAR, 
	title VARCHAR, 
	source_file VARCHAR, 
	processing_date TIMESTAMP WITHOUT TIME ZONE, 
	metadata JSON, 
	content_json JSON, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(job_id) REFERENCES jobs (id), 
	UNIQUE (document_id)
);
CREATE TABLE sections (
	id VARCHAR NOT NULL, 
	document_id VARCHAR NOT NULL, 
	title VARCHAR, 
	page_range JSON, 
	summary VARCHAR, 
	processed_content VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(document_id) REFERENCES documents (id)
);
CREATE TABLE concepts (
	id VARCHAR NOT NULL, 
	section_id VARCHAR NOT NULL, 
	name VARCHAR, 
	embedding JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(section_id) REFERENCES sections (id)
);
CREATE TABLE quizzes (
	id VARCHAR NOT NULL, 
	section_id VARCHAR NOT NULL, 
	question VARCHAR, 
	type VARCHAR, 
	options JSON, 
	correct_answer VARCHAR, 
	justification VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(section_id) REFERENCES sections (id)
);
CREATE TABLE mobile_cards (
	id VARCHAR NOT NULL, 
	section_id VARCHAR NOT NULL, 
	title VARCHAR, 
	content VARCHAR, 
	PRIMARY KEY (id), 
	FOREIGN KEY(section_id) REFERENCES sections (id)
);

CREATE TABLE chat_sessions (
	id VARCHAR NOT NULL,
	document_id VARCHAR NOT NULL,
	created_at TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(document_id) REFERENCES documents (id)
);

CREATE TABLE chat_messages (
	id VARCHAR NOT NULL,
	session_id VARCHAR NOT NULL,
	role VARCHAR NOT NULL,
	content VARCHAR NOT NULL,
	created_at TIMESTAMP WITHOUT TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(session_id) REFERENCES chat_sessions (id)
);
