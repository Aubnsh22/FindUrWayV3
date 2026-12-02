select
  job_id, source, title, company, location, category,
  salary_min, salary_max, skills, is_demo, opportunity_type, published_at, fetched_at
from {{ source('app', 'job_listings') }}
where job_id is not null and title is not null
