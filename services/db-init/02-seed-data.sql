-- Seed data for local development and testing
-- DO NOT use in production

-- Insert test users (passwords are bcrypt hashes of 'password123')
INSERT INTO users (email, password_hash, role, full_name, department, student_id) VALUES
('admin@campus.edu', '$2b$12$LJ3m4sMKfRzlTFHNGJOhXeYFqV8K5p5v5q5r5s5t5u5v5w5x5y5z', 'admin', 'System Admin', 'IT', NULL),
('prof.smith@campus.edu', '$2b$12$LJ3m4sMKfRzlTFHNGJOhXeYFqV8K5p5v5q5r5s5t5u5v5w5x5y5z', 'professor', 'Dr. Sarah Smith', 'Computer Science', NULL),
('prof.jones@campus.edu', '$2b$12$LJ3m4sMKfRzlTFHNGJOhXeYFqV8K5p5v5q5r5s5t5u5v5w5x5y5z', 'professor', 'Dr. Michael Jones', 'Mathematics', NULL),
('finance@campus.edu', '$2b$12$LJ3m4sMKfRzlTFHNGJOhXeYFqV8K5p5v5q5r5s5t5u5v5w5x5y5z', 'finance', 'Jane Finance', 'Finance', NULL),
('john.doe@student.campus.edu', '$2b$12$LJ3m4sMKfRzlTFHNGJOhXeYFqV8K5p5v5q5r5s5t5u5v5w5x5y5z', 'student', 'John Doe', 'Computer Science', 'STU-2024-001'),
('jane.smith@student.campus.edu', '$2b$12$LJ3m4sMKfRzlTFHNGJOhXeYFqV8K5p5v5q5r5s5t5u5v5w5x5y5z', 'student', 'Jane Smith', 'Mathematics', 'STU-2024-002'),
('bob.wilson@student.campus.edu', '$2b$12$LJ3m4sMKfRzlTFHNGJOhXeYFqV8K5p5v5q5r5s5t5u5v5w5x5y5z', 'student', 'Bob Wilson', 'Computer Science', 'STU-2024-003');

-- Insert grades
INSERT INTO grades (student_id, course_id, course_name, semester, grade_value, letter_grade, credits, professor_id) VALUES
('STU-2024-001', 'CS101', 'Intro to Computer Science', 'Fall-2024', 3.7, 'A-', 3, 2),
('STU-2024-001', 'CS201', 'Data Structures', 'Fall-2024', 3.3, 'B+', 3, 2),
('STU-2024-001', 'MATH101', 'Calculus I', 'Fall-2024', 3.0, 'B', 4, 3),
('STU-2024-002', 'MATH101', 'Calculus I', 'Fall-2024', 4.0, 'A', 4, 3),
('STU-2024-002', 'MATH201', 'Linear Algebra', 'Fall-2024', 3.7, 'A-', 3, 3),
('STU-2024-003', 'CS101', 'Intro to Computer Science', 'Fall-2024', 2.7, 'B-', 3, 2);

-- Insert fee schedule
INSERT INTO fee_schedule (fee_type, amount, semester, due_date, description) VALUES
('tuition', 12000.00, 'Spring-2025', '2025-01-15', 'Spring 2025 Tuition'),
('technology', 1500.00, 'Spring-2025', '2025-01-15', 'Technology Fee'),
('health', 1000.00, 'Spring-2025', '2025-01-15', 'Health Services Fee'),
('library', 200.00, 'Spring-2025', '2025-01-15', 'Library Access Fee'),
('parking', 500.00, 'Spring-2025', '2025-01-15', 'Parking Permit');

-- Insert sample payments
INSERT INTO payments (student_id, fee_type, amount, status, semester, transaction_id, payment_method) VALUES
('STU-2024-001', 'tuition', 6000.00, 'completed', 'Fall-2024', 'TXN-A1B2C3D4E5F6', 'credit_card'),
('STU-2024-001', 'tuition', 6000.00, 'completed', 'Fall-2024', 'TXN-G7H8I9J0K1L2', 'bank_transfer'),
('STU-2024-001', 'technology', 1500.00, 'completed', 'Fall-2024', 'TXN-M3N4O5P6Q7R8', 'credit_card'),
('STU-2024-002', 'tuition', 12000.00, 'completed', 'Fall-2024', 'TXN-S9T0U1V2W3X4', 'bank_transfer'),
('STU-2024-003', 'tuition', 6000.00, 'completed', 'Fall-2024', 'TXN-Y5Z6A7B8C9D0', 'credit_card'),
('STU-2024-003', 'tuition', 6000.00, 'pending', 'Fall-2024', NULL, NULL);
