select category, date_trunc('month', fetched_at) as month,
       count(*) as salary_observations,
       avg((salary_min + salary_max) / 2.0) as avg_salary_midpoint
from {{ ref('fct_job_market') }}
where salary_min is not null and salary_max is not null
  and salary_min >= 0 and salary_max >= salary_min
  and not is_demo
group by category, date_trunc('month', fetched_at)
