set local search_path = libravoice_private;

CREATE TABLE admin_audit (
	id SERIAL NOT NULL, 
	action VARCHAR(80) NOT NULL, 
	resource TEXT NOT NULL, 
	timestamp TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

alter table admin_audit enable row level security;

CREATE TABLE agent_configuration (
	id SERIAL NOT NULL, 
	preferences JSON NOT NULL, 
	PRIMARY KEY (id)
);

alter table agent_configuration enable row level security;

CREATE TABLE books (
	id SERIAL NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	author VARCHAR(255) NOT NULL, 
	isbn VARCHAR(32), 
	branch VARCHAR(32) NOT NULL, 
	category VARCHAR(120) NOT NULL, 
	publisher VARCHAR(180), 
	publication_year INTEGER, 
	description TEXT, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_books_author ON books (author);

CREATE INDEX ix_books_branch ON books (branch);

CREATE INDEX ix_books_category ON books (category);

CREATE INDEX ix_books_id ON books (id);

CREATE UNIQUE INDEX ix_books_isbn ON books (isbn);

CREATE INDEX ix_books_title ON books (title);

alter table books enable row level security;

CREATE TABLE call_insights (
	call_id VARCHAR(128) NOT NULL, 
	report JSON NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (call_id)
);

alter table call_insights enable row level security;

CREATE TABLE call_sessions (
	id SERIAL NOT NULL, 
	call_id VARCHAR(64) NOT NULL, 
	stream_sid VARCHAR(64), 
	masked_caller_number VARCHAR(64) NOT NULL, 
	started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	ended_at TIMESTAMP WITH TIME ZONE, 
	duration_seconds INTEGER NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	disconnect_reason VARCHAR(255), 
	total_messages INTEGER NOT NULL, 
	PRIMARY KEY (id)
);

CREATE UNIQUE INDEX ix_call_sessions_call_id ON call_sessions (call_id);

CREATE INDEX ix_call_sessions_id ON call_sessions (id);

CREATE INDEX ix_call_sessions_masked_caller_number ON call_sessions (masked_caller_number);

CREATE INDEX ix_call_sessions_started_at ON call_sessions (started_at);

CREATE INDEX ix_call_sessions_status ON call_sessions (status);

CREATE INDEX ix_call_sessions_stream_sid ON call_sessions (stream_sid);

alter table call_sessions enable row level security;

CREATE TABLE call_summary_jobs (
	call_id VARCHAR(128) NOT NULL, 
	state VARCHAR(32) NOT NULL, 
	summary JSON, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (call_id)
);

CREATE INDEX ix_call_summary_jobs_state ON call_summary_jobs (state);

alter table call_summary_jobs enable row level security;

CREATE TABLE issue_reviews (
	call_id VARCHAR(128) NOT NULL, 
	note VARCHAR(500) NOT NULL, 
	resolved BOOLEAN NOT NULL, 
	PRIMARY KEY (call_id)
);

alter table issue_reviews enable row level security;

CREATE TABLE library_information (
	id SERIAL NOT NULL, 
	information_type VARCHAR(80) NOT NULL, 
	information_value TEXT NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_library_information_id ON library_information (id);

CREATE UNIQUE INDEX ix_library_information_information_type ON library_information (information_type);

alter table library_information enable row level security;

CREATE TABLE student_accounts (
	registration_number VARCHAR(20) NOT NULL, 
	password_salt VARCHAR(64) NOT NULL, 
	password_hash VARCHAR(128) NOT NULL, 
	must_change_password BOOLEAN NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (registration_number)
);

alter table student_accounts enable row level security;

CREATE TABLE book_copies (
	id SERIAL NOT NULL, 
	book_id INTEGER NOT NULL, 
	accession_number VARCHAR(64) NOT NULL, 
	availability_status VARCHAR(32) NOT NULL, 
	shelf_number VARCHAR(32) NOT NULL, 
	rack_number VARCHAR(32) NOT NULL, 
	floor VARCHAR(64) NOT NULL, 
	department VARCHAR(120) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX ix_book_copies_accession_number ON book_copies (accession_number);

CREATE INDEX ix_book_copies_availability_status ON book_copies (availability_status);

CREATE INDEX ix_book_copies_book_id ON book_copies (book_id);

CREATE INDEX ix_book_copies_id ON book_copies (id);

alter table book_copies enable row level security;

CREATE TABLE book_suggestions (
	id SERIAL NOT NULL, 
	registration_number VARCHAR(20) NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	author VARCHAR(255) NOT NULL, 
	publisher VARCHAR(180), 
	reason TEXT NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	admin_note TEXT, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(registration_number) REFERENCES student_accounts (registration_number)
);

CREATE INDEX ix_book_suggestions_created_at ON book_suggestions (created_at);

CREATE INDEX ix_book_suggestions_id ON book_suggestions (id);

CREATE INDEX ix_book_suggestions_registration_number ON book_suggestions (registration_number);

CREATE INDEX ix_book_suggestions_status ON book_suggestions (status);

alter table book_suggestions enable row level security;

CREATE TABLE call_transcripts (
	id SERIAL NOT NULL, 
	transcript_id VARCHAR(64) NOT NULL, 
	call_id VARCHAR(64) NOT NULL, 
	speaker VARCHAR(32) NOT NULL, 
	transcript_text TEXT NOT NULL, 
	timestamp TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(call_id) REFERENCES call_sessions (call_id) ON DELETE CASCADE
);

CREATE INDEX ix_call_transcripts_call_id ON call_transcripts (call_id);

CREATE INDEX ix_call_transcripts_id ON call_transcripts (id);

CREATE INDEX ix_call_transcripts_speaker ON call_transcripts (speaker);

CREATE INDEX ix_call_transcripts_timestamp ON call_transcripts (timestamp);

CREATE UNIQUE INDEX ix_call_transcripts_transcript_id ON call_transcripts (transcript_id);

alter table call_transcripts enable row level security;

CREATE TABLE demo_reservations (
	id SERIAL NOT NULL, 
	reservation_id VARCHAR(64) NOT NULL, 
	student_id VARCHAR(64) NOT NULL, 
	book_id INTEGER NOT NULL, 
	copy_id INTEGER, 
	status VARCHAR(32) NOT NULL, 
	requested_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	cancellation_reason VARCHAR(255), 
	PRIMARY KEY (id), 
	FOREIGN KEY(book_id) REFERENCES books (id) ON DELETE CASCADE, 
	FOREIGN KEY(copy_id) REFERENCES book_copies (id) ON DELETE SET NULL
);

CREATE INDEX ix_demo_reservations_book_id ON demo_reservations (book_id);

CREATE INDEX ix_demo_reservations_copy_id ON demo_reservations (copy_id);

CREATE INDEX ix_demo_reservations_id ON demo_reservations (id);

CREATE INDEX ix_demo_reservations_requested_at ON demo_reservations (requested_at);

CREATE UNIQUE INDEX ix_demo_reservations_reservation_id ON demo_reservations (reservation_id);

CREATE INDEX ix_demo_reservations_status ON demo_reservations (status);

CREATE INDEX ix_demo_reservations_student_id ON demo_reservations (student_id);

alter table demo_reservations enable row level security;

revoke all on all tables in schema libravoice_private from public, anon, authenticated;
