-- HR Management System (HCM) Database Schema
-- Derived from ЛР2 Class Diagram (ADR-002)
-- Compatible with PostgreSQL 17

-- Drop existing tables in dependency order (for clean rebuild)
DROP TABLE IF EXISTS resumes CASCADE;
DROP TABLE IF EXISTS applications CASCADE;
DROP TABLE IF EXISTS vacancies CASCADE;
DROP TABLE IF EXISTS candidates CASCADE;
DROP TABLE IF EXISTS employees CASCADE;

-- ============================================================
-- EMPLOYEES (Generalization: HRManager, Recruiter inherit)
-- ============================================================
CREATE TABLE employees (
    id BIGSERIAL PRIMARY KEY,
    full_name VARCHAR(255) NOT NULL,
    identity_number VARCHAR(20) NOT NULL UNIQUE,  -- Ukrainian RNOKPP/tax ID
    position VARCHAR(100) NOT NULL,
    department_id INTEGER NOT NULL,
    role VARCHAR(20) NOT NULL CHECK (role IN ('employee', 'hr_manager', 'recruiter')),
    -- HRManager specific
    hr_license_key VARCHAR(100),
    -- Recruiter specific
    recruiter_rank VARCHAR(50),
    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_employees_role ON employees(role);
CREATE INDEX idx_employees_department ON employees(department_id);
CREATE INDEX idx_employees_identity ON employees(identity_number);

-- ============================================================
-- CANDIDATES (External applicants)
-- ============================================================
CREATE TABLE candidates (
    id BIGSERIAL PRIMARY KEY,
    full_name VARCHAR(255) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    phone VARCHAR(30),
    identity_number VARCHAR(20) UNIQUE,  -- For Diia verification
    diia_verified BOOLEAN NOT NULL DEFAULT FALSE,
    diia_verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_candidates_email ON candidates(email);
CREATE INDEX idx_candidates_identity ON candidates(identity_number);

-- ============================================================
-- VACANCIES (Owned by Recruiter, aggregates Resumes)
-- ============================================================
CREATE TABLE vacancies (
    id BIGSERIAL PRIMARY KEY,
    title VARCHAR(255) NOT NULL,
    description TEXT,
    requirements TEXT,  -- Structured requirements for AI screening
    status VARCHAR(20) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'closed', 'filled')),
    budget NUMERIC(12, 2) NOT NULL CHECK (budget >= 0),
    currency VARCHAR(3) NOT NULL DEFAULT 'UAH',
    recruiter_id BIGINT NOT NULL REFERENCES employees(id) ON DELETE RESTRICT,
    department_id INTEGER NOT NULL,
    published_at TIMESTAMPTZ,
    closed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_vacancies_status ON vacancies(status);
CREATE INDEX idx_vacancies_recruiter ON vacancies(recruiter_id);
CREATE INDEX idx_vacancies_department ON vacancies(department_id);

-- ============================================================
-- RESUMES (Belong to Candidate, associated with Vacancy via Application)
-- Aggregation: Vacancy ◄─── Resume (via applications)
-- ============================================================
CREATE TABLE resumes (
    id BIGSERIAL PRIMARY KEY,
    candidate_id BIGINT NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
    vacancy_id BIGINT REFERENCES vacancies(id) ON DELETE SET NULL,  -- Null if general resume
    skills_text TEXT NOT NULL,  -- Parsed skills for AI screening
    raw_content TEXT,  -- Original resume text/PDF content
    match_score REAL CHECK (match_score >= 0 AND match_score <= 1),  -- AI screening score
    review_status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending', 'screening', 'reviewed', 'accepted', 'rejected')),
    parsed_at TIMESTAMPTZ,
    scored_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_resumes_candidate ON resumes(candidate_id);
CREATE INDEX idx_resumes_vacancy ON resumes(vacancy_id);
CREATE INDEX idx_resumes_status ON resumes(review_status);
CREATE INDEX idx_resumes_match_score ON resumes(match_score);

-- ============================================================
-- APPLICATIONS (Join: Candidate + Vacancy + Resume)
-- Represents the "Submit Application" use case
-- ============================================================
CREATE TABLE applications (
    id BIGSERIAL PRIMARY KEY,
    candidate_id BIGINT NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
    vacancy_id BIGINT NOT NULL REFERENCES vacancies(id) ON DELETE CASCADE,
    resume_id BIGINT NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
    status VARCHAR(20) NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted', 'screening', 'under_review', 'interview', 'offer', 'hired', 'rejected', 'withdrawn')),
    screened_at TIMESTAMPTZ,
    reviewed_at TIMESTAMPTZ,
    decided_at TIMESTAMPTZ,
    recruiter_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (candidate_id, vacancy_id)  -- One application per candidate per vacancy
);

CREATE INDEX idx_applications_vacancy ON applications(vacancy_id);
CREATE INDEX idx_applications_candidate ON applications(candidate_id);
CREATE INDEX idx_applications_status ON applications(status);
CREATE INDEX idx_applications_resume ON applications(resume_id);

-- ============================================================
-- DIAA VERIFICATION LOG (Audit trail for DiiaIntegrationService)
-- ============================================================
CREATE TABLE diia_verifications (
    id BIGSERIAL PRIMARY KEY,
    candidate_id BIGINT NOT NULL REFERENCES candidates(id) ON DELETE CASCADE,
    identity_number VARCHAR(20) NOT NULL,
    request_payload JSONB NOT NULL,
    response_payload JSONB,
    success BOOLEAN NOT NULL,
    error_message TEXT,
    verified_data JSONB,  -- Parsed verified data from Diia
    requested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMPTZ
);

CREATE INDEX idx_diia_candidate ON diia_verifications(candidate_id);
CREATE INDEX idx_diia_success ON diia_verifications(success);

-- ============================================================
-- AI SCREENING LOG (Audit trail for AIScreeningModule)
-- ============================================================
CREATE TABLE ai_screenings (
    id BIGSERIAL PRIMARY KEY,
    resume_id BIGINT NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
    vacancy_id BIGINT NOT NULL REFERENCES vacancies(id) ON DELETE CASCADE,
    model_version VARCHAR(50) NOT NULL,
    match_score REAL NOT NULL CHECK (match_score >= 0 AND match_score <= 1),
    details JSONB,  -- Breakdown: skills_match, experience_match, etc.
    screened_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_ai_screening_resume ON ai_screenings(resume_id);
CREATE INDEX idx_ai_screening_vacancy ON ai_screenings(vacancy_id);

-- ============================================================
-- HELPER FUNCTION: Update updated_at timestamp
-- ============================================================
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Apply updated_at triggers
CREATE TRIGGER update_employees_updated_at BEFORE UPDATE ON employees FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_candidates_updated_at BEFORE UPDATE ON candidates FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_vacancies_updated_at BEFORE UPDATE ON vacancies FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_resumes_updated_at BEFORE UPDATE ON resumes FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_applications_updated_at BEFORE UPDATE ON applications FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ============================================================
-- SAMPLE DATA (for development/testing)
-- ============================================================
-- Recruiter
INSERT INTO employees (full_name, identity_number, position, department_id, role, recruiter_rank)
VALUES ('Олена Петренко', '1234567890', 'Senior Recruiter', 1, 'recruiter', 'lead');

-- HR Manager
INSERT INTO employees (full_name, identity_number, position, department_id, role, hr_license_key)
VALUES ('Андрій Коваленко', '0987654321', 'HR Manager', 1, 'hr_manager', 'HR-LIC-2026-001');

-- Regular Employee
INSERT INTO employees (full_name, identity_number, position, department_id, role)
VALUES ('Марія Шевченко', '1122334455', 'Software Engineer', 2, 'employee');

-- Sample Vacancy
INSERT INTO vacancies (title, description, requirements, status, budget, recruiter_id, department_id, published_at)
VALUES (
    'Python Developer',
    'We are looking for a Python developer to join our team.',
    'Python, FastAPI, PostgreSQL, Docker, REST APIs, 3+ years experience',
    'published',
    60000.00,
    1,  -- recruiter_id (Олена Петренко)
    2,  -- department_id (Engineering)
    CURRENT_TIMESTAMP
);

-- Sample Candidate
INSERT INTO candidates (full_name, email, phone, identity_number, diia_verified, diia_verified_at)
VALUES ('Іван Іваненко', 'ivan@example.com', '+380501234567', '5566778899', TRUE, CURRENT_TIMESTAMP);

-- Sample Resume for the candidate
INSERT INTO resumes (candidate_id, vacancy_id, skills_text, raw_content, review_status, parsed_at)
VALUES (
    1,  -- candidate_id
    1,  -- vacancy_id
    'Python, FastAPI, PostgreSQL, Docker, Kubernetes, REST APIs, Git, CI/CD, 4 years experience',
    'Full resume text here...',
    'pending',
    CURRENT_TIMESTAMP
);

-- Sample Application
INSERT INTO applications (candidate_id, vacancy_id, resume_id, status)
VALUES (1, 1, 1, 'submitted');