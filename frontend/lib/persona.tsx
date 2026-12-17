"use client";

import { createContext, useContext, useEffect, useState } from "react";

/** Demo personas (not authentication): sent as X-Actor on every change. */
export const PERSONAS = [
  { actor: "organizer:demo", label: "Organizer" },
  { actor: "volunteer:v1", label: "Volunteer 1" },
  { actor: "volunteer:v2", label: "Volunteer 2" },
] as const;

type PersonaContextValue = { actor: string; setActor: (a: string) => void; isOrganizer: boolean };

const PersonaContext = createContext<PersonaContextValue | null>(null);
const STORAGE_KEY = "warmchain.actor";

export function PersonaProvider({ children }: { children: React.ReactNode }) {
  const [actor, setActorState] = useState<string>(PERSONAS[0].actor);

  useEffect(() => {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved && PERSONAS.some((p) => p.actor === saved)) setActorState(saved);
  }, []);

  const setActor = (a: string) => {
    setActorState(a);
    window.localStorage.setItem(STORAGE_KEY, a);
  };

  return (
    <PersonaContext.Provider value={{ actor, setActor, isOrganizer: actor.startsWith("organizer:") }}>
      {children}
    </PersonaContext.Provider>
  );
}

export function usePersona(): PersonaContextValue {
  const ctx = useContext(PersonaContext);
  if (!ctx) throw new Error("usePersona must be used inside PersonaProvider");
  return ctx;
}
