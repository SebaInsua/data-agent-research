-- Migration: 001_research_cache.sql
-- Ejecutar con: psql < migrations/001_research_cache.sql
-- Crear tabla research_cache + índices

CREATE TABLE IF NOT EXISTS research_cache (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Clave compuesta para búsqueda exacta
    source_name     VARCHAR(100) NOT NULL,
    market          VARCHAR(100) NOT NULL,
    niche           TEXT,
    
    -- Queries normalizadas y ordenadas (JSONB exacto con = no @>)
    queries         JSONB NOT NULL,
    
    -- Evidencias completas como array JSON
    evidence        JSONB NOT NULL DEFAULT '[]'::jsonb,
    
    -- Procedencia explícita: solo LIVE permitido (no MOCK)
    original_source VARCHAR(20) NOT NULL DEFAULT 'live',
    
    -- Fecha y expiración calculadas explícitamente (NO generated)
    collected_at    TIMESTAMPTZ NOT NULL DEFAULT now(),  -- Fecha original de recolección
    ttl_hours       INTEGER NOT NULL DEFAULT 168,
    created_at      TIMESTAMPTZ NOT NULL,                 -- Momento de almacenamiento en caché
    expires_at      TIMESTAMPTZ NOT NULL,                  -- calculated explicitly in Python

    -- CHECK constraints después de columnas (con comas entre ellas)
    CONSTRAINT chk_ttl_positive CHECK (ttl_hours > 0),
    CONSTRAINT chk_live_only CHECK (original_source = 'live')
);

-- Índices creados independientemente:
CREATE INDEX IF NOT EXISTS idx_source_market_niche ON research_cache(source_name, market, niche);
CREATE INDEX IF NOT EXISTS idx_expires_at ON research_cache(expires_at);
CREATE INDEX IF NOT EXISTS idx_market_created ON research_cache(market, created_at);
