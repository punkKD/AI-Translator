export const TRANSLATION_SETTINGS = [
  { value: 'General', label: 'General', description: "Let the AI decide the tone" },
  { value: 'Office', label: 'Office', description: 'Professional, workplace correspondence' },
  { value: 'Meeting', label: 'Meeting', description: 'Formal, business discussion' },
  { value: 'Casual talk', label: 'Casual talk', description: 'Relaxed, everyday conversation' },
  { value: 'Restaurant', label: 'Restaurant', description: 'Ordering food, speaking with staff' },
  { value: 'Travel', label: 'Travel', description: 'Directions, transport, tourism' },
  { value: 'Sermon', label: 'Sermon', description: 'Religious or spiritual address' },
  { value: 'Medical', label: 'Medical', description: 'Clinical or healthcare setting' },
  // Marker value -- the component swaps this for a text input rather than
  // sending "Custom" itself as the context.
  { value: '__custom__', label: 'Custom…', description: 'Describe your own setting' },
]
