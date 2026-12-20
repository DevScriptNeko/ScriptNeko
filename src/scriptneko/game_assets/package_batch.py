# SPDX-License-Identifier: GPL-3.0-only
"""Optional synchronous package batch; all consumers are provisional."""
from collections.abc import Mapping
from .batch import _ACTIVE,_Outputs,fail,index_capture,plain_config
from .context import native_context_to_dict
from .contracts import MAX_ARCHIVE_MEMBERS,MAX_GAME_SOURCES,GameAssetError,asset_identity,configuration
from .registry import _callback,_invoke

def read_members(registry,identity,sources,index,member_keys,consumer,config=None,*,context,version=None,before_member=None):
    identity=asset_identity(identity)
    snapshot=index_capture(index,identity)
    if type(member_keys) not in (tuple,list) or len(member_keys)>MAX_ARCHIVE_MEMBERS:
        fail('Package batch requires bounded exact member keys')
    keys=tuple(member_keys);rows_by_key={row[0]:row for row in snapshot[-1]}
    if any(type(key) is not str or key not in rows_by_key for key in keys) or len(set(keys))!=len(keys):
        fail('Package batch requested duplicate, malformed or unknown keys')
    if not isinstance(sources,Mapping) or not 1<=len(sources)<=MAX_GAME_SOURCES:
        fail('Package batch requires bounded source mapping')
    try:
        captured=dict(sources)
        if len(captured)!=len(sources) or any(sources[key] is not value for key,value in captured.items()):
            fail('Package batch sources changed during capture')
    except (KeyError,RuntimeError,TypeError,ValueError) as error:
        raise GameAssetError('contract','Package batch source mapping cannot be captured') from error
    codec=registry.get_package_codec(identity,version)
    language=native_context_to_dict(context)
    original_config=configuration({} if config is None else config)
    original_config_snapshot=plain_config(original_config)
    selected=registry._package_context(codec,original_config,context)
    if plain_config(selected)!=original_config_snapshot:fail('Package validator changed configuration')
    if native_context_to_dict(context)!=language:fail('Package context changed during validation')
    config_snapshot=plain_config(selected)
    _callback(consumer)
    if before_member is not None:_callback(before_member)
    rows=tuple(rows_by_key[key] for key in keys)
    token_keys=tuple((id(registry),id(value)) for value in captured.values())
    active=_ACTIVE.get()
    if any(key in active for key in token_keys):fail('Package batch cannot reenter the same source transaction')
    token=_ACTIVE.set((*active,*token_keys));outputs=_Outputs(index,identity,snapshot,rows,consumer,before_member)
    try:
        outputs.assert_index(complete=True)
        reads=registry._package_sources(captured)
        if native_context_to_dict(context)!=language:outputs.violation('Package batch language context changed')
        api=getattr(codec,'batch_read_api_version',None)
        if api is not None and (type(api) is not int or api!=1):fail('Optional package batch API must be exact integer 1')
        if keys:
            wrappers=tuple((id(registry),id(value)) for value in reads.values())
            wrapper_token=_ACTIVE.set((*_ACTIVE.get(),*wrappers))
            try:
                if api is None:
                    for key in keys:
                        validated=registry._package_context(codec,selected,context)
                        if plain_config(validated)!=config_snapshot:outputs.violation('Package validator changed configuration')
                        for stream in reads.values():stream.seek(0)
                        with outputs.open(key) as writer:
                            result=_invoke(codec.read_member,reads,index,key,writer,validated,context=context)
                            if result is not None:outputs.violation('Package member provider must return None synchronously')
                            if plain_config(validated)!=config_snapshot:outputs.violation('Package member provider changed configuration')
                else:
                    callback=getattr(codec,'read_members',None);_callback(callback)
                    outputs.assert_index(complete=True)
                    result=_invoke(callback,reads,index,keys,outputs.open,selected,context=context)
                    if result is not None:outputs.violation('Package batch provider must return None synchronously')
            finally:_ACTIVE.reset(wrapper_token)
        if plain_config(selected)!=config_snapshot:outputs.violation('Package batch configuration changed')
        if native_context_to_dict(context)!=language:outputs.violation('Package batch language context changed')
        try:
            changed=(len(sources)!=len(captured) or any(key not in sources or sources[key] is not value for key,value in captured.items()))
        except (KeyError,RuntimeError,TypeError,ValueError) as error:
            raise GameAssetError('contract','Package batch source mapping changed') from error
        if changed:outputs.violation('Package batch source mapping changed')
        outputs.finish()
        return None
    finally:
        outputs.abort();_ACTIVE.reset(token)
