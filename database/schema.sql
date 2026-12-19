-- Create the growth tracking schema
CREATE TABLE IF NOT EXISTS growth_logs (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT TIMEZONE('utc'::text, NOW()) NOT NULL,
    child_name VARCHAR(100) NOT NULL,
    metric_type VARCHAR(50) NOT NULL CHECK (metric_type IN ('height', 'weight')),
    numerical_value REAL NOT NULL,
    measurement_unit VARCHAR(20) NOT NULL CHECK (measurement_unit IN ('cm', 'in', 'kg', 'lbs'))
);

-- Index the name and timestamps for optimal query performance during analytical queries
CREATE INDEX IF NOT EXISTS idx_growth_logs_child_name ON growth_logs (child_name);
CREATE INDEX IF NOT EXISTS idx_growth_logs_created_at ON growth_logs (created_at);
