import { createContext, useContext } from 'react';

/** { user, setUser, settings, setSettings, subscription, setSubscription, signOut } for the signed-in session. */
export const AppContext = createContext(null);
export const useApp = () => useContext(AppContext);

const RANK = { cashier: 1, manager: 2, owner: 3 };
export const hasRole = (user, minimum) => Boolean(user) && RANK[user.role] >= RANK[minimum];
