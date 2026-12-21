import React from 'react';
import { useDkMany } from '../../data/dkData';
import { Page, Loaded, Auto, words } from '../kit';

/** A DK module with no layout of its own yet: each of its data files laid out by <Auto>. */
export default function GenericPage({ module }) {
  const files = module.files || [];
  const state = useDkMany(Object.fromEntries(files.map((f) => [f, f])));
  return (
    <Page title={module.label} sub={module.hint}>
      <Loaded state={state}>
        {(data) => files.map((f) => (data[f] ? <Auto key={f} data={data[f]} title={files.length > 1 ? words(f) : null} /> : null))}
      </Loaded>
    </Page>
  );
}
