import { describe, expect, it } from 'vitest';
import { en } from '../en';

const t = en.people;

describe('people texts (MF-58/T4)', () => {
  it('the groups and the roles', () => {
    expect(t.groups).toEqual({ waiting: 'Waiting for a role', access: 'Have access', none: 'No access' });
    expect(t.roles).toEqual({ owner: 'Owner', editor: 'Editor', closed: 'Closed' });
  });

  it('a note for each case', () => {
    expect(t.notes).toEqual({
      notListed: "Can't sign in any more. The role counts again if the address comes back.",
      onlyOwner: 'The only owner. To change this, make someone else an owner first.',
      owner: 'Sees and changes everything, and this page',
      editor: 'Sees and changes everything except this page',
      closed: "Can't see any data",
      waiting: 'Signs in, but sees no data. Choose a role.',
    });
  });

  it('closing access, for oneself and for another', () => {
    expect(t.youWontSeeData).toBe("You won't see any data any more.");
    expect(t.wontSeeData('a@example.com')).toBe("a@example.com won't see any data any more.");
  });
});
