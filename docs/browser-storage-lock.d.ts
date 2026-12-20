/** Cross-tab Web Storage operations finish their task checkpoint before release. */
export interface StorageLock {
    <T>(name: string, action: () => T|Promise<T>): Promise<T>;
}
