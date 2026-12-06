-- dim_order_status - bring the seed in line with the source's current status domain
-- (doc section 6.3, rule S-17; revision 1.13).
--
-- Migration 003 seeded six statuses from the domain as it stood when the pipeline was profiled.
-- PRINTSYNC now constrains orders.status to five values: Pending, In Production, In Transit,
-- Delivered and Cancelled. In Transit and Cancelled have no dimension row, so T16 - a critical
-- check - fails any batch that contains one.
--
-- Keys 1-6 are deliberately left alone: published facts reference them and a renumber would
-- rewrite history. The three statuses no longer produced at source stay for the same reason - a
-- historical fact still has to resolve. Two new keys are appended.
--
-- In Transit is backlog work: the job has left production but not reached the customer.
-- Cancelled is terminal: the job is closed, but it was never delivered, so it is not funnel
-- revenue. This is a source change, not a new business rule invented by the pipeline.

ALTER TABLE public.dim_order_status
    DROP CONSTRAINT dim_order_status_position,
    ADD CONSTRAINT dim_order_status_position CHECK (status_order BETWEEN 1 AND 8);

INSERT INTO public.dim_order_status (status_key, status_name, status_order, is_backlog, is_terminal)
VALUES
    (7, 'In Transit', 7, true,  false),
    (8, 'Cancelled',  8, false, true)
ON CONFLICT (status_key) DO NOTHING;
