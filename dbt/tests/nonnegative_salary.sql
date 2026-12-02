select job_id from {{ ref('stg_jobs') }}
where salary_min < 0 or salary_max < 0 or salary_min > salary_max
