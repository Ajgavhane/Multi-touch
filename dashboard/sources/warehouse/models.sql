select * from (values
    ('first_touch', 'First touch', 1, 'What starts conversations?'),
    ('last_touch', 'Last touch', 2, 'What converts to pipeline?'),
    ('linear', 'Linear', 3, 'Who was involved at all?'),
    ('time_decay', 'Time decay', 4, 'What happened near the decision?'),
    ('u_shaped', 'U-shaped', 5, 'Sourcing plus conversion'),
    ('w_shaped', 'W-shaped', 6, 'Full-funnel enterprise view')
) as m (model, model_label, sort_order, question)
