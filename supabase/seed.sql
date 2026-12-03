-- Run after the initial migration. Insert sources for the authenticated user in an application.
-- This seed expects replacements for :user_id and is useful via Supabase SQL editor parameters.
insert into public.job_sources (id,user_id,name,type,enabled,config)
values
(gen_random_uuid(), auth.uid(), 'TopJobs.lk','scraper',true,'{"base_url":"https://topjobs.lk","delay_seconds":3}'::jsonb),
(gen_random_uuid(), auth.uid(), 'Adzuna','api',true,'{}'::jsonb),
(gen_random_uuid(), auth.uid(), 'Reed','api',true,'{}'::jsonb),
(gen_random_uuid(), auth.uid(), 'JSearch','api',true,'{}'::jsonb),
(gen_random_uuid(), auth.uid(), 'Greenhouse','ats_feed',true,'{"boards_url":"https://boards-api.greenhouse.io/v1/boards"}'::jsonb),
(gen_random_uuid(), auth.uid(), 'Lever','ats_feed',true,'{"boards_url":"https://api.lever.co/v0/postings"}'::jsonb)
on conflict do nothing;

insert into public.companies (id,user_id,name,website,ats_vendor,ats_slug,country)
values
(gen_random_uuid(),auth.uid(),'Stripe','https://stripe.com','greenhouse','stripe','United States'),
(gen_random_uuid(),auth.uid(),'Shopify','https://shopify.com','greenhouse','shopify','Canada'),
(gen_random_uuid(),auth.uid(),'GitLab','https://gitlab.com','greenhouse','gitlab','Remote'),
(gen_random_uuid(),auth.uid(),'Cloudflare','https://cloudflare.com','greenhouse','cloudflare','United States')
on conflict do nothing;
