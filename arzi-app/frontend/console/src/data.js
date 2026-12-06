import { createContext, useContext } from 'react'

// Shared data: the queue and review lists (polled once for the whole app), reference lists and the officer.
export const DataCtx = createContext(null)
export const useData = () => useContext(DataCtx)
