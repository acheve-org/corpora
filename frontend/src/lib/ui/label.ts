/** A label without its leading "+" or "→", for a button that shows the action's icon instead. */
export const bare = (label: string): string => label.replace(/^[+→]\s*/, '');
