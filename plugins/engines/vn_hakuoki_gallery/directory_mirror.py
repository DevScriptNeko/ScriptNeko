"""Write-through adapter retaining only an emitted native directory prefix.

SPDX-License-Identifier: GPL-3.0-only
Payload bytes are never retained and cannot be read through this adapter.
"""
class DirectoryMirror:
    def __init__(self,output,prefix_size):
        if type(prefix_size) is not int or not 20<=prefix_size<=20+8192*288:
            raise ValueError('Invalid bounded native directory mirror')
        self.output=output
        self.prefix=bytearray(prefix_size)
        self.valid=0
        self.extent=0

    def tell(self):
        return self.output.tell()

    def seek(self,offset,whence=0):
        if type(offset) is not int or whence not in (0,1,2):
            raise ValueError('Invalid directory mirror seek')
        position=offset if whence==0 else (self.tell() if whence==1 else self.extent)+offset
        if position<0:
            raise ValueError('Negative directory mirror position')
        return self.output.seek(position)

    def write(self,body):
        if not isinstance(body,(bytes,bytearray,memoryview)) or len(body)>4*1024**2:
            raise ValueError('Directory mirror requires bounded byte chunks')
        start=self.tell()
        written=self.output.write(body)
        if type(written) is not int or written!=len(body):
            raise ValueError('Incomplete native write-through output')
        if start<len(self.prefix):
            end=min(len(self.prefix),start+len(body))
            if start>self.valid:
                raise ValueError('Native directory write would leave an opaque hole')
            self.prefix[start:end]=body[:end-start]
            self.valid=max(self.valid,end)
        self.extent=max(self.extent,start+len(body))
        return written

    def read(self,amount):
        start=self.tell()
        if type(amount) is not int or amount<0 or start+amount>self.valid:
            raise ValueError('Native payload readback is outside the prefix-only mirror')
        result=bytes(self.prefix[start:start+amount])
        self.seek(start+amount)
        return result

    def truncate(self,amount=None):
        amount=self.tell() if amount is None else amount
        if type(amount) is not int or amount<0:
            raise ValueError('Invalid directory mirror truncate')
        result=self.output.truncate(amount)
        self.extent=amount
        if amount<self.valid:
            self.valid=amount
            self.prefix[amount:]=bytes(len(self.prefix)-amount)
        return result
