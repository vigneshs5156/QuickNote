import { createContext, useContext } from 'react';

/** { user, settings, setSettings, signOut } for the signed-in session. */
export const AppContext = createContext(null);
export const useApp = () => useContext(AppContext);

const RANK = { cashier: 1, manager: 2, owner: 3 };
export const hasRole = (user, minimum) => Boolean(user) && RANK[user.role] >= RANK[minimum];
