-- Campus Platform Database Schema
-- Author: Alpha Yerroh Barrie

-- Users table with role-based access
CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(50) NOT NULL CHECK (role IN ('student', 'professor', 'admin', 'finance')),
    full_name VARCHAR(255) NOT NULL,
    department VARCHAR(100),
    student_id VARCHAR(50) UNIQUE,
    is_active BOOLEAN DEFAULT true,
    failed_login_attempts INTEGER DEFAULT 0,
    locked_until TIMESTAMP,
    last_login TIMESTAMP,
    mfa_enabled BOOLEAN DEFAULT false,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Grades table
CREATE TABLE IF NOT EXISTS grades (
    id SERIAL PRIMARY KEY,
    student_id VARCHAR(50) NOT NULL REFERENCES users(student_id),
    course_id VARCHAR(50) NOT NULL,
    course_name VARCHAR(255) NOT NULL,
    semester VARCHAR(20) NOT NULL,
    grade_value DECIMAL(4,2) NOT NULL CHECK (grade_value >= 0 AND grade_value <= 4.0),
    letter_grade VARCHAR(2) NOT NULL,
    credits INTEGER NOT NULL DEFAULT 3,
    professor_id INTEGER NOT NULL REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Payments table
CREATE TABLE IF NOT EXISTS payments (
    id SERIAL PRIMARY KEY,
    student_id VARCHAR(50) NOT NULL REFERENCES users(student_id),
    fee_type VARCHAR(50) NOT NULL CHECK (fee_type IN ('tuition', 'lab_fee', 'library', 'technology', 'health', 'parking')),
    amount DECIMAL(10,2) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'completed', 'failed', 'refunded')),
    semester VARCHAR(20) NOT NULL,
    transaction_id VARCHAR(100) UNIQUE,
    payment_method VARCHAR(50),
    description TEXT,
    processed_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Fee schedule
CREATE TABLE IF NOT EXISTS fee_schedule (
    id SERIAL PRIMARY KEY,
    fee_type VARCHAR(50) NOT NULL,
    amount DECIMAL(10,2) NOT NULL,
    semester VARCHAR(20) NOT NULL,
    due_date DATE NOT NULL,
    description TEXT,
    is_mandatory BOOLEAN DEFAULT true
);

-- Login attempts for security monitoring
CREATE TABLE IF NOT EXISTS login_attempts (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL,
    ip_address VARCHAR(45) NOT NULL,
    user_agent VARCHAR(500),
    success BOOLEAN NOT NULL,
    failure_reason VARCHAR(100),
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Audit log for compliance.
-- Schema must stay in sync with services/audit-service/app/main.py's
-- AuditLog ORM model. user_id is a free-text VARCHAR (not an FK to users)
-- because audit events are also written by service accounts and internal
-- callers who don't have a row in the users table.
CREATE TABLE IF NOT EXISTS audit_log (
    id SERIAL PRIMARY KEY,
    user_id VARCHAR(100),
    action VARCHAR(50) NOT NULL,
    resource_type VARCHAR(50) NOT NULL,
    resource_id VARCHAR(100),
    details JSONB,
    source_service VARCHAR(50) NOT NULL DEFAULT 'unknown',
    ip_address VARCHAR(45),
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for performance
CREATE INDEX idx_grades_student ON grades(student_id);
CREATE INDEX idx_grades_course ON grades(course_id);
CREATE INDEX idx_grades_semester ON grades(semester);
CREATE INDEX idx_payments_student ON payments(student_id);
CREATE INDEX idx_payments_status ON payments(status);
CREATE INDEX idx_login_attempts_email ON login_attempts(email);
CREATE INDEX idx_login_attempts_timestamp ON login_attempts(timestamp);
CREATE INDEX idx_audit_log_user ON audit_log(user_id);
CREATE INDEX idx_audit_log_timestamp ON audit_log(timestamp);
CREATE INDEX idx_audit_log_action ON audit_log(action);
CREATE INDEX idx_audit_log_source_service ON audit_log(source_service);

-- Row-level security (RLS) for multi-tenant access control
ALTER TABLE grades ENABLE ROW LEVEL SECURITY;
ALTER TABLE payments ENABLE ROW LEVEL SECURITY;

-- Students can only see their own grades
CREATE POLICY student_grades_policy ON grades
    FOR SELECT
    USING (student_id = current_setting('app.current_student_id', true));

-- Students can only see their own payments
CREATE POLICY student_payments_policy ON payments
    FOR SELECT
    USING (student_id = current_setting('app.current_student_id', true));

-- Professors can see grades they assigned
CREATE POLICY professor_grades_policy ON grades
    FOR ALL
    USING (professor_id = current_setting('app.current_user_id', true)::integer);
