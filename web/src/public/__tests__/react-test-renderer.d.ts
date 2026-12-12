declare module 'react-test-renderer' {
  import type { ReactElement } from 'react';

  export interface ReactTestInstance {
    type: string | ((...args: unknown[]) => unknown);
    props: Record<string, any>;
    children: Array<ReactTestInstance | string>;
    findByProps(props: Record<string, unknown>): ReactTestInstance;
    findAllByProps(props: Record<string, unknown>): ReactTestInstance[];
    findByType(type: unknown): ReactTestInstance;
    findAllByType(type: unknown): ReactTestInstance[];
    findAll(predicate: (node: ReactTestInstance) => boolean): ReactTestInstance[];
  }

  export interface ReactTestRenderer {
    root: ReactTestInstance;
    toJSON(): unknown;
    update(nextElement: ReactElement): void;
    unmount(): void;
  }

  export function create(
    nextElement: ReactElement,
    options?: { createNodeMock?: (element: ReactElement) => unknown },
  ): ReactTestRenderer;

  export function act(callback: () => void | Promise<void>): Promise<void> & void;
}
