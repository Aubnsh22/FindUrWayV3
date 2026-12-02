select job_id, source, category, company, location, salary_min, salary_max,
       is_demo, published_at, fetched_at
from {{ ref('stg_jobs') }}
