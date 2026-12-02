select distinct jobs.job_id, lower(trim(skill.value)) as skill_name
from {{ ref('stg_jobs') }} as jobs
cross join lateral jsonb_array_elements_text(jobs.skills::jsonb) as skill(value)
where trim(skill.value) <> ''
